"""Run external tools, drain captured output and retain bounded failure causes."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import re
import json
import threading
from collections import deque

from .diagnostics import DISABLED, clean_text
from .progress import PREFIX
from .terminal import strip_escapes


class ScriptError(RuntimeError):
    pass


def options(*, hidden: bool = False) -> dict:
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW} if hidden else {}
    return {"start_new_session": True}


def stop(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def run(arguments: list[str], *, on_line=None, diagnostics=None, quiet=False, input_text=None):
    diag = diagnostics or DISABLED
    started = time.monotonic()
    diag.event("app", "tool_started", tool=arguments[0])
    output = (dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                   text=True, encoding="utf-8", errors="replace", bufsize=1)
              if on_line or diag.enabled or quiet or input_text is not None else {})
    if input_text is not None:
        output["stdin"] = subprocess.PIPE
    tail = deque(maxlen=12)
    failures = deque(maxlen=6)
    context = 0
    with subprocess.Popen(arguments, **output, **options()) as process:
        writer = None
        if input_text is not None:
            def feed():
                try:
                    with process.stdin:
                        process.stdin.write(input_text)
                except (BrokenPipeError, OSError):
                    pass  # The child's exit/error remains the authoritative result.
            writer = threading.Thread(target=feed, daemon=True)
            writer.start()
        try:
            if output:
                for line in process.stdout:
                    stripped = strip_escapes(line).strip()
                    if stripped and stripped != "ERROR:" and not stripped.startswith(PREFIX):
                        message = clean_text(stripped)
                        tail.append(message)
                        if re.search(r"(?i)\b(error|failed|failure|invalid|denied|unable|not found|no such|cannot|could not|timed out)\b", message):
                            failures.append(message)
                            context = 2
                        elif context and line.startswith((" ", "\t")):
                            failures.append(message)
                            context -= 1
                        else:
                            context = 0
                    diag.line(line)
                    if on_line:
                        on_line(line)
                    elif not quiet:
                        print(line, end="", file=sys.stderr)
            code = process.wait()
        except BaseException as exc:
            stop(process)
            diag.error("app", "tool_interrupted", exc, tool=arguments[0], exitcode=process.returncode,
                       elapsed=time.monotonic() - started)
            raise
        finally:
            if writer is not None:
                writer.join(timeout=5)
    diag.event("app", "tool_finished", tool=arguments[0], exitcode=code, elapsed=time.monotonic() - started)
    if code:
        # Prefer a cause over routine output after the failure.
        details = list(dict.fromkeys(failures or tail))[-3:]
        raise ScriptError(
            f"{Path(arguments[0]).name} wurde mit Exitcode {code} beendet.\n"
            + ("Ursache: " + " | ".join(details) if details else
               "Keine Fehlermeldung verfügbar." if output else "Die Originalmeldung steht darüber."))


def capture_json(arguments, *, timeout=60, limit=4 * 1024 * 1024):
    """Bound a read-only probe in time/memory. Never log its raw media URLs."""
    buffers = [bytearray(), bytearray()]
    oversized = threading.Event()
    def drain(stream, index):
        with stream:
            while chunk := stream.read(4096):
                if index == 0:
                    remaining = limit - len(buffers[0])
                    buffers[0].extend(chunk[:max(0, remaining)])
                    if len(chunk) > remaining:
                        oversized.set()
                else:
                    buffers[1].extend(chunk)
                    del buffers[1][:-8192]

    with subprocess.Popen(arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options(hidden=True)) as process:
        readers = [threading.Thread(target=drain, args=(stream, index), daemon=True)
                   for index, stream in enumerate((process.stdout, process.stderr))]
        for reader in readers:
            reader.start()
        started = time.monotonic()
        try:
            while process.poll() is None:
                if oversized.wait(.05):
                    raise ScriptError("Quellenprüfung: Metadaten überschreiten das Größenlimit.")
                if time.monotonic() - started > timeout:
                    raise ScriptError("Quellenprüfung: Zeitlimit überschritten.")
        except BaseException:
            stop(process)
            raise
        finally:
            for reader in readers:
                reader.join(timeout=2)
    if any(reader.is_alive() for reader in readers):
        raise ScriptError("Quellenprüfung: Metadatenausgabe wurde nicht rechtzeitig geschlossen.")
    if oversized.is_set():
        raise ScriptError("Quellenprüfung: Metadaten überschreiten das Größenlimit.")
    if process.returncode:
        cause = clean_text(buffers[1].decode("utf-8", errors="replace"))
        raise ScriptError(f"Quellenprüfung: yt-dlp Exitcode {process.returncode}. {cause}")
    try:
        return json.loads(buffers[0].decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ScriptError("Quellenprüfung: ungültige JSON-Antwort.") from exc
