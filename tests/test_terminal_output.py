"""Terminal contract and real classic-console resize/launcher regression."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from songdownloader.progress import DownloadProgress, PREFIX
from songdownloader.selection import columns, prepare_choices, preview
from songdownloader.metadata import Candidate, Metadata, SourceResult
from songdownloader.tools import ScriptError, run
from songdownloader.media import download, plan_download, execute_download
from tests.source_fixtures import checked
from songdownloader.terminal import strip_escapes, terminal_width, write_lines
from tests.terminal_console import write_capture


def update(**values):
    return PREFIX + json.dumps({"status": "downloading", "total": 100, **values}) + "\n"


class OutputTests(unittest.TestCase):
    def test_status_accent_keeps_text_legible_and_obeys_no_color(self):
        class ConsoleStream(io.StringIO):
            def isatty(self):
                return True

        for no_color, expected in ((False, True), (True, False)):
            with self.subTest(no_color=no_color), patch("songdownloader.terminal.os.name", "posix"), \
                 patch.dict(os.environ, {"TERM": "xterm", **({"NO_COLOR": ""} if no_color else {})}, clear=True):
                stream = ConsoleStream()
                write_lines("Fehler", "  Music/音楽.mp3", stream=stream, tone="error")
                output = stream.getvalue()
                self.assertEqual("\x1b[31m>\x1b[39m" in output, expected)
                self.assertIn("Fehler\n  Music/音楽.mp3", strip_escapes(output))
        stream = io.StringIO()
        write_lines("Fehler", stream=stream, tone="error")
        self.assertEqual(stream.getvalue(), "Fehler\n")

    def test_verbose_stream_keeps_selected_detail_and_filters_errors_and_transport(self):
        stream = io.StringIO()
        bar = DownloadProgress(stream, interactive=False, messages=True)
        bar.line(update(downloaded=80))
        bar.line("[download] Destination: https://media.example/signed?token=private\n")
        bar.line("[ExtractAudio] Destination: audio.mp3\n")
        bar.line("[ExtractAudio] routine follow-up\n")
        bar.line("ERROR: Read timed out.\n")
        bar.line("routine output\n")
        output = stream.getvalue()
        self.assertIn("[ExtractAudio] Destination: audio.mp3", output)
        self.assertIn("[URL entfernt]", output)
        self.assertEqual(output.count("In MP3 konvertieren"), 1)
        for unwanted in ("private", "https://", "Read timed out", "routine output", PREFIX):
            self.assertNotIn(unwanted, output)

    def test_fixture_captures_preserve_stream_order_controls_and_repeated_values(self):
        events = [("stdout", "\rDownload 50%\rDownload 100%\n"),
                  ("stderr", "WARNING: fixture\n"),
                  ("stdout", "音楽 e\u0301\n音楽 e\u0301\n")]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_capture(root, {"events": events, "preview_calls": 1})
            for name in ("stdout", "stderr", "combined"):
                expected = "".join(text for stream, text in events if name == "combined" or stream == name)
                self.assertEqual((root / (name + ".txt")).read_bytes(), expected.encode("utf-8"))
            self.assertEqual(json.loads((root / "result.json").read_text(encoding="utf-8"))["preview_calls"], 1)

    def test_redirected_warning_has_no_cursor_controls_and_keeps_its_text(self):
        stream = io.StringIO()
        bar = DownloadProgress(stream, interactive=False, messages=False)
        bar.line("\x1b[33mWARNING: codec\x1b[0m\r detail " + "long " * 30 + "\n")
        self.assertNotIn("\x1b", stream.getvalue())
        self.assertNotIn("\r", stream.getvalue())
        self.assertIn("WARNING: codec  detail", stream.getvalue())
        self.assertEqual(stream.getvalue().replace("\n", "").count("long"), 30)

    def test_progress_uses_the_actual_output_stream_width(self):
        class Stream(io.StringIO):
            def fileno(self):
                return 44
        stream = Stream()
        with patch("songdownloader.terminal.os.get_terminal_size", return_value=os.terminal_size((61, 24))) as actual, \
             patch("songdownloader.terminal.shutil.get_terminal_size") as fallback:
            self.assertEqual(terminal_width(stream), 60)
            bar = DownloadProgress(stream, interactive=True)
            bar.line(update(downloaded=25, eta=12000))
        actual.assert_called_with(44)
        fallback.assert_not_called()
        self.assertLessEqual(len(stream.getvalue().lstrip("\r")), 60)

    def test_download_failure_and_cancellation_report_retained_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            cfg = {"downloads": folder, "tools": {name: name for name in ("yt-dlp", "ffmpeg", "deno")}}
            for failure, expected in ((ScriptError("unprefixed conversion failure"), ScriptError),
                                      (OSError("executable vanished"), ScriptError), (KeyboardInterrupt(), KeyboardInterrupt)):
                with self.subTest(failure=failure), patch("songdownloader.media.run", side_effect=failure), \
                     self.assertRaises(expected) as raised:
                    execute_download(plan_download(checked("SoundCloud"), cfg), cfg["tools"])
                self.assertIn(str(folder), str(raised.exception))

    def test_timeout_is_reported_once_without_progress_records_or_cleanup(self):
        stream = io.StringIO()
        bar = DownloadProgress(stream, interactive=True, messages=False)
        with self.assertRaises(ScriptError) as raised:
            run([sys.executable, "-c", "import sys; print('decoder failed: invalid input'); "
                 "print('ERROR:'); print('  [download] Read timed out.'); "
                 f"[print('\x1b[36m' + {update(downloaded=87, eta=311).strip()!r} + '\x1b[0m') for _ in range(30)]; "
                 "[print('[tool] routine cleanup') for _ in range(30)]; sys.exit(7)"],
                quiet=True, on_line=bar.line)
        message = str(raised.exception)
        self.assertEqual(message.count("Read timed out"), 1)
        self.assertIn("Exitcode 7", message)
        self.assertNotIn(PREFIX, message)
        self.assertNotIn("routine cleanup", message)
        self.assertNotIn("ERROR:", stream.getvalue())
        self.assertIn("87.0%", stream.getvalue())

    def test_warning_continuations_and_repeated_finished_records(self):
        stream = io.StringIO()
        bar = DownloadProgress(stream, interactive=False, messages=False)
        bar.line("WARNING: format issue\n")
        bar.line("  necessary codec explanation\n")
        bar.line("[ExtractAudio] Destination: hidden\n")
        for _ in range(3):
            bar.line(update(status="finished", downloaded=100))
        self.assertIn("necessary codec explanation", stream.getvalue())
        self.assertNotIn("Destination", stream.getvalue())
        self.assertEqual(stream.getvalue().count("Download abgeschlossen"), 1)

    def test_progress_shrinking_cannot_pad_past_the_new_width(self):
        stream = io.StringIO()
        bar = DownloadProgress(stream, interactive=True)
        with patch("songdownloader.terminal.shutil.get_terminal_size", return_value=os.terminal_size((120, 24))):
            bar.line(update(downloaded=1, eta=10000))
        before = len(stream.getvalue())
        with patch("songdownloader.terminal.shutil.get_terminal_size", return_value=os.terminal_size((30, 24))):
            bar.line(update(downloaded=50))
        self.assertLessEqual(len(stream.getvalue()[before:].lstrip("\r")), 29)

    def test_context_and_paths_are_explicitly_wrapped_without_losing_characters(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            audio = root / ("Long source " * 8 + ".mp3")
            metadata = Metadata(title="音楽 e\u0301", artist="Artist", album="Album")
            source = SourceResult("Shazam", "results", "3 samples", (Candidate("s", metadata, "supported", True),))
            choices, main, reason = prepare_choices((source,), root, audio)
            out = io.StringIO()
            with patch("songdownloader.selection.terminal_width", return_value=59):
                preview(audio, choices, main, reason, (source,), {"title": "context " * 20}, stream=out)
            for line in out.getvalue().splitlines():
                self.assertLessEqual(columns(line), 59)
            # Continuations are plain lines; the full path can be reconstructed.
            self.assertIn(str(audio), "".join(out.getvalue().splitlines()))


@unittest.skipUnless(os.name == "nt" and shutil.which("uv") and shutil.which("ffmpeg"), "Windows, uv and FFmpeg required")
class WindowsConsoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repository = Path(__file__).resolve().parents[1]
        scratch = cls.repository / ".test-data"
        scratch.mkdir(exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(prefix="terminal-", dir=scratch)
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.project = cls.root / "Project with spaces"
        cls.project.mkdir()
        cls.fixture = cls.repository / "tests" / "terminal_console.py"
        for name in ("songdl.cmd", "pyproject.toml", "uv.lock", ".python-version"):
            shutil.copy2(cls.repository / name, cls.project / name)
        (cls.project / "songdl.py").write_text(
            "import runpy\nrunpy.run_path(" + repr(str(cls.fixture)) + ", run_name='__main__')\n", encoding="utf-8")
        cls.environment = os.environ.copy()
        for name in ("UV_PROJECT_ENVIRONMENT", "UV_PROJECT", "UV_WORKING_DIRECTORY", "UV_PYTHON", "VIRTUAL_ENV"):
            cls.environment.pop(name, None)
        cls.environment.update(UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never")
        sync = subprocess.run([shutil.which("uv"), "sync", "--locked", "--project", str(cls.project)],
                              env=cls.environment, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if sync.returncode:
            raise RuntimeError(sync.stderr)

    def session(self, shell, launcher, *, approve=False, debug=False):
        folder = self.root / f"{shell}-{launcher}-{'save' if approve else 'retain'}-{'debug' if debug else 'normal'}"
        folder.mkdir()
        if launcher == "python":
            command = [sys.executable, str(self.fixture)]
        elif launcher == "uv":
            command = [shutil.which("uv"), "run", "--locked", "--project", str(self.repository), "--", "python", str(self.fixture)]
        else:
            command = [str(self.project / "songdl.cmd")]
        environment = {**self.environment, "SONGDL_CONSOLE_FIXTURE": str(folder),
                       "SONGDL_CONSOLE_SHELL": shell, "SONGDL_CONSOLE_LAUNCHER": launcher,
                       "SONGDL_CONSOLE_APPROVE": "1" if approve else "0", "SONGDL_CONSOLE_DEBUG": "1" if debug else "0"}
        if shell == "cmd":
            invocation = '"' + os.environ["COMSPEC"] + '" /d /s /c "' + subprocess.list2cmdline(command) + '"'
        else:
            invocation = ["powershell.exe", "-NoLogo", "-NoProfile", "-Command",
                          "& " + " ".join("'" + part.replace("'", "''") + "'" for part in command)]
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        with subprocess.Popen(invocation, cwd=self.repository, env=environment, startupinfo=startup,
                              creationflags=subprocess.CREATE_NEW_CONSOLE) as process:
            try:
                process.wait(timeout=30)
            except BaseException:
                from songdownloader.tools import stop
                stop(process)
                raise
        failure = folder / "failure.txt"
        self.assertFalse(failure.exists(), failure.read_text(encoding="utf-8") if failure.exists() else "")
        result_path = folder / "result.json"
        self.assertTrue(result_path.exists(), f"No console result: {shell}/{launcher}, exit {process.returncode}")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        for name in ("stdout", "stderr", "combined"):
            expected = "".join(text for stream, text in result["events"] if name == "combined" or stream == name)
            self.assertEqual((folder / (name + ".txt")).read_bytes(), expected.encode("utf-8"))
        self.assertTrue(result["interactive"])
        self.assertTrue(result["console_owner"])
        self.assertIn("console", result["console_window_class"].casefold())
        self.assertEqual(result["recognize_calls"], 1, (folder / "stderr.txt").read_text(encoding="utf-8"))
        self.assertEqual(result["preview_calls"], 1)
        self.assertEqual(result["save_calls"], int(approve))
        self.assertEqual(result["tag_calls"], int(approve))
        self.assertEqual(result["code"], 0 if approve else 1)
        self.assertEqual(result["source_unchanged"], not approve)
        self.assertEqual(len(result["saved_files"]), int(approve))
        stdout = "".join(text for stream, text in result["events"] if stream == "stdout")
        stderr = "".join(text for stream, text in result["events"] if stream == "stderr")
        combined = "".join(text for _, text in result["events"])
        result["normalized_transcript"] = combined.replace("\n  ", "").replace("\n", "").replace(str(folder), "<fixture>")
        self.assertEqual(stdout.count("Songvorschläge"), 1)
        self.assertEqual(combined.count("Songvorschläge"), 1)
        self.assertIn("HTTP 429", stdout)
        self.assertNotIn("Songvorschläge", stderr)
        for snapshot in result["snapshots"]:
            screen = "\n".join(snapshot["lines"])
            self.assertEqual(screen.count("Songvorschläge"), 0 if snapshot["phase"] == "after_progress" else 1,
                             f"{shell}/{launcher} debug={debug} {snapshot['phase']} width={snapshot['width']}")
        self.assertEqual({size["width"] for size in result["sizes"]}, {60, 80, 120})
        if debug:
            records = [json.loads(line) for path in (folder / "logs").rglob("metadata.jsonl")
                       for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(sum(record["event"] == "preview" for record in records), 1)
            self.assertEqual(sum(record["event"] == "decision" for record in records), 1)
        else:
            self.assertNotIn("[1/3]", combined)
            self.assertNotIn("MP3 vorhanden", combined)
            self.assertFalse((folder / "logs").exists())
        return result

    def test_cmd_and_powershell_direct_uv_and_launcher_resize_without_replaying_choice(self):
        for shell in ("cmd", "powershell"):
            transcripts = []
            for launcher in ("python", "uv", "songdl"):
                with self.subTest(shell=shell, launcher=launcher):
                    result = self.session(shell, launcher)
                    transcripts.append(result)
            if len(transcripts) == 3:
                self.assertEqual(transcripts[0]["normalized_transcript"], transcripts[1]["normalized_transcript"])
                self.assertEqual(transcripts[0]["normalized_transcript"], transcripts[2]["normalized_transcript"])

    def test_console_approval_and_debug_write_once(self):
        self.session("cmd", "python", approve=True)
        self.session("powershell", "uv", approve=True, debug=True)


if __name__ == "__main__":
    unittest.main()
