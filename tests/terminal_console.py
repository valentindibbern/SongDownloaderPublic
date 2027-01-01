"""Harmless offline fixture for real, hidden Windows console acceptance.

Only services/configuration are replaced. The production console-input guard,
native input(), renderer, diagnostics and file/tag operations run unchanged.
"""
import ctypes
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid
from unittest.mock import patch


def write_capture(root, result):
    """Keep application writes verbatim, independently of host reflow/copy."""
    for name in ("stdout", "stderr", "combined"):
        text = "".join(text for stream, text in result["events"]
                       if name == "combined" or stream == name)
        (root / (name + ".txt")).write_bytes(text.encode("utf-8"))
    (root / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


class Coord(ctypes.Structure):
    _fields_ = [("x", w.SHORT), ("y", w.SHORT)]


class Rect(ctypes.Structure):
    _fields_ = [("left", w.SHORT), ("top", w.SHORT), ("right", w.SHORT), ("bottom", w.SHORT)]


class BufferInfo(ctypes.Structure):
    _fields_ = [("size", Coord), ("cursor", Coord), ("attributes", w.WORD),
                ("window", Rect), ("maximum", Coord)]


class Key(ctypes.Structure):
    _fields_ = [("down", w.BOOL), ("repeat", w.WORD), ("vk", w.WORD),
                ("scan", w.WORD), ("char", w.WCHAR), ("control", w.DWORD)]


class InputRecord(ctypes.Structure):
    _fields_ = [("type", w.WORD), ("key", Key)]


class Cell(ctypes.Structure):
    _fields_ = [("char", w.WCHAR), ("attributes", w.WORD)]


class Console:
    def __init__(self):
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.GetStdHandle.argtypes = [w.DWORD]
        self.api.GetStdHandle.restype = w.HANDLE
        self.api.GetConsoleWindow.restype = w.HWND
        self.api.GetConsoleScreenBufferInfo.argtypes = [w.HANDLE, ctypes.POINTER(BufferInfo)]
        self.api.SetConsoleScreenBufferSize.argtypes = [w.HANDLE, Coord]
        self.api.SetConsoleWindowInfo.argtypes = [w.HANDLE, w.BOOL, ctypes.POINTER(Rect)]
        self.api.ReadConsoleOutputW.argtypes = [w.HANDLE, ctypes.POINTER(Cell), Coord, Coord, ctypes.POINTER(Rect)]
        self.api.WriteConsoleInputW.argtypes = [w.HANDLE, ctypes.POINTER(InputRecord), w.DWORD, ctypes.POINTER(w.DWORD)]
        self.output = self.api.GetStdHandle(-11 & 0xffffffff)
        self.input = self.api.GetStdHandle(-10 & 0xffffffff)

    @staticmethod
    def check(ok):
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    def info(self):
        result = BufferInfo()
        self.check(self.api.GetConsoleScreenBufferInfo(self.output, ctypes.byref(result)))
        return result

    def resize(self, width):
        info = self.info()
        small = Rect(0, 0, min(width - 1, info.window.right - info.window.left), 19)
        self.check(self.api.SetConsoleWindowInfo(self.output, True, ctypes.byref(small)))
        self.check(self.api.SetConsoleScreenBufferSize(self.output, Coord(width, 2000)))
        # The hidden PowerShell host on a virtual display can have a smaller
        # viewport than the console buffer. Exercise the full buffer width.
        resized = self.info()
        if resized.size.x != width:
            raise RuntimeError(f"Expected {width} buffer columns, got {resized.size.x}")
        window = Rect(0, 0, min(width, resized.maximum.x) - 1, min(24, resized.maximum.y) - 1)
        self.check(self.api.SetConsoleWindowInfo(self.output, True, ctypes.byref(window)))

    def snapshot(self):
        info = self.info()
        height = info.cursor.y + 1
        cells = (Cell * (info.size.x * height))()
        region = Rect(0, 0, info.size.x - 1, height - 1)
        self.check(self.api.ReadConsoleOutputW(self.output, cells, Coord(info.size.x, height), Coord(0, 0), ctypes.byref(region)))
        # Read actual cells, not a flat character count: CJK occupies two cells
        # and would otherwise shift all later row boundaries in the capture.
        return {"width": info.size.x, "cursor": [info.cursor.x, info.cursor.y],
                "lines": ["".join(cell.char or " " for cell in cells[index:index + info.size.x]
                                  if not cell.attributes & 0x200).rstrip()
                          for index in range(0, len(cells), info.size.x)]}

    def type_line(self, text):
        events = []
        for char in text + "\r":
            for down in (True, False):
                events.append(InputRecord(1, Key(down, 1, 13 if char == "\r" else 0, 0, char, 0)))
        records = (InputRecord * len(events))(*events)
        written = w.DWORD()
        self.check(self.api.WriteConsoleInputW(self.input, records, len(records), ctypes.byref(written)))
        if written.value != len(records):
            raise RuntimeError("Incomplete native fixture input")


class Tee:
    def __init__(self, stream, name, events, callback):
        self.stream, self.name, self.events, self.callback = stream, name, events, callback

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def write(self, text):
        self.events.append((self.name, text))
        result = self.stream.write(text)
        self.stream.flush()
        self.callback(text)
        return result


def fixture(*, panel=False):
    root = Path(os.environ["SONGDL_CONSOLE_FIXTURE"]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    console = Console()
    if not panel:
        console.resize(80)
    events, snapshots, sizes = [], [], []
    prompts = 0
    approve = os.environ.get("SONGDL_CONSOLE_APPROVE") == "1"
    debug = os.environ.get("SONGDL_CONSOLE_DEBUG") == "1"
    # Record the real owner of the console window, not a guess from the shell.
    owner = w.DWORD()
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    user.GetWindowThreadProcessId(console.api.GetConsoleWindow(), ctypes.byref(owner))
    user.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    window_class = ctypes.create_unicode_buffer(256)
    user.GetClassNameW(console.api.GetConsoleWindow(), window_class, len(window_class))
    host = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                           f"(Get-Process -Id {owner.value}).ProcessName"],
                          capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW, check=True).stdout.strip()

    def resize(width, phase):
        console.resize(width)
        sizes.append({"phase": phase, "width": console.info().size.x})

    def on_write(text):
        nonlocal prompts
        if not panel and "Schlüssel wählen | j/y: Hauptempfehlung" in text:
            prompts += 1
            snapshots.append({"phase": "before_resize_at_choice", **console.snapshot()})
            for width in (60, 120, 80):
                resize(width, "at_choice")
                snapshots.append({"phase": "after_resize_at_choice", **console.snapshot()})
            console.type_line("y" if approve else "maybe")
            if not approve:
                console.type_line("n")

    # The input stream is deliberately untouched: the real Windows console guard runs.
    old_out, old_err = sys.stdout, sys.stderr
    sys.stdout = Tee(old_out, "stdout", events, on_write)
    sys.stderr = Tee(old_err, "stderr", events, on_write)
    try:
        from songdownloader.cli import interactive_terminal, main
        from songdownloader.diagnostics import Diagnostics
        from songdownloader.library import save_confirmed, write_tags
        from songdownloader.metadata import SourceResult
        from songdownloader.progress import DownloadProgress, PREFIX
        from songdownloader.recognition import proposal
        from songdownloader.selection import preview
        interactive = interactive_terminal()
        if not interactive:
            raise RuntimeError("The real production console guard rejected the fixture")
        audio = root / "downloads" / "Synthetic Original 音楽.mp3"
        audio.parent.mkdir()
        subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=3", "-q:a", "0", str(audio)],
                       check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        original = audio.read_bytes()

        def local_download(url, config, video, **kwargs):
            video.update(title="Controlled video 音楽 e\u0301 " + "long context " * 10, channel="Fixture")
            progress = DownloadProgress(messages=debug)
            updates = [(None, value) for value in range(0, 101, 5)] if panel else [(80, 1), (60, 25), (120, 50), (60, 75), (80, 100)]
            for width, value in updates:
                if width:
                    resize(width, "progress")
                progress.line(PREFIX + json.dumps({"status": "finished" if value == 100 else "downloading",
                                                   "downloaded": value, "total": 100, "eta": 12000}))
                if panel:
                    time.sleep(.3)
            progress.close()
            snapshots.append({"phase": "after_progress", **console.snapshot()})
            return audio

        answer = {"matches": [{"id": "1"}], "track": {"key": "1", "title": "Fixture 音楽 e\u0301", "subtitle": "Artist"}}
        identity = proposal([answer, answer, answer], 180, [18, 81, 135])
        cfg = {"tools": {}, "output": root / "Music", "downloads": audio.parent}
        with patch("songdownloader.cli.load_settings", return_value=cfg), \
             patch("songdownloader.cli.find_tool", side_effect=lambda name, value: name), \
             patch("songdownloader.cli.download", side_effect=local_download), \
             patch("songdownloader.recognition.identify", return_value=identity) as recognize, \
             patch("songdownloader.metadata.itunes_proposals", return_value=SourceResult("iTunes", "technical_failure", "HTTP 429 fixture")), \
             patch("songdownloader.selection.preview", wraps=preview) as render, \
             patch("songdownloader.library.save_confirmed", wraps=save_confirmed) as save, \
             patch("songdownloader.library.write_tags", wraps=write_tags) as tags, \
             patch("songdownloader.cli.Diagnostics", side_effect=lambda: Diagnostics(root / "logs")), \
             patch("songdownloader.diagnostics.Diagnostics.tool_versions"):
            code = main((["-d"] if debug else []) + ["https://youtu.be/jNQXAC9IVRw"])
        snapshots.append({"phase": "after_decision", **console.snapshot()})
        paths = list((root / "Music").rglob("*.mp3"))
        result = {"code": code, "interactive": interactive, "console_owner": host, "console_owner_pid": owner.value,
                  "console_window_class": window_class.value,
                  "shell": os.environ["SONGDL_CONSOLE_SHELL"], "launcher": os.environ["SONGDL_CONSOLE_LAUNCHER"],
                  "recognize_calls": recognize.call_count, "preview_calls": render.call_count,
                  "save_calls": save.call_count, "tag_calls": tags.call_count,
                  "source_exists": audio.exists(), "source_unchanged": audio.exists() and audio.read_bytes() == original,
                  "saved_files": [str(path) for path in paths], "sizes": sizes, "snapshots": snapshots,
                  "events": events}
        write_capture(root, result)
        return code
    finally:
        sys.stdout, sys.stderr = old_out, old_err


if __name__ == "__main__":
    repository = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(repository))
    panel = "--panel" in sys.argv
    if panel:
        os.environ.update(SONGDL_CONSOLE_FIXTURE=str(repository / ".test-data" / "terminal-panel" / uuid.uuid4().hex),
                          SONGDL_CONSOLE_SHELL="user-hosted terminal panel", SONGDL_CONSOLE_LAUNCHER="manual fixture",
                          SONGDL_CONSOLE_APPROVE="0", SONGDL_CONSOLE_DEBUG="1" if "--debug" in sys.argv else "0")
    try:
        code = fixture(panel=panel)
    except BaseException:
        import traceback
        root = Path(os.environ["SONGDL_CONSOLE_FIXTURE"])
        (root / "failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
    if panel:
        print("Terminaltest-Mitschnitt: " + str(Path(os.environ["SONGDL_CONSOLE_FIXTURE"]) / "result.json"))
        raise SystemExit(code)
