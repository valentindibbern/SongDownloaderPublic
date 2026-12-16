"""Opt-in, bounded local diagnostics; never controls a media decision."""
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
import re
import sys
import subprocess
import time
import traceback
import uuid

from .terminal import strip_escapes
from .installation import diagnostic_root


def clean_text(value):
    text = strip_escapes(str(value))
    text = re.sub(
        r"(?im)[\"']?\b(?:authorization|proxy-authorization|cookie|set-cookie)[\"']?\s*[:=][^\r\n]*",
        "[Zugangsdaten entfernt]",
        text
    )
    text = re.sub(
        r"(?i)\bBearer\s+[^\s,;]+",
        "Bearer [entfernt]",
        text
    )
    # No arbitrary URLs from tools, exceptions or responses: they may be signed.
    text = re.sub(
        r"https?://[^\s<>\"']+",
        "[URL entfernt]",
        text,
        flags=re.I
    )
    text = re.sub(
        r"data:audio/[^\s\"']+",
        "[Audiodaten entfernt]",
        text,
        flags=re.I
    )
    text = re.sub(
        r"(?i)([\"']?(?:api[_-]?key|access[_-]?token|token|password|secret|signature|sig|key)[\"']?\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;&]+)",
        r"\1[entfernt]",
        text
    )
    text = "".join(c if c.isprintable() or c == "\n" else " " for c in text)
    return text if len(text) <= 2000 else text[:2000] + " …[gekürzt]"


def bounded(value, depth=0):
    if depth > 6: return "[Tiefe begrenzt]"

    if isinstance(value, dict):
        result = {}
        for key, item in list(value.items())[:40]:
            name = clean_text(key)
            result[name] = (
                "[entfernt]"
                if re.search(r"(?i)cookie|authorization|password|secret|signature|token|api.?key",name)
                else bounded(item, depth + 1)
            )
        if len(value) > 40: result["_truncated"] = len(value) - 40
        return result

    if isinstance(value, (list, tuple)):
        return ([bounded(item, depth + 1) for item in value[:40]]
                + (["[Liste gekürzt]"] if len(value) > 40 else []))

    if value is None or isinstance(value, (bool, int, float)): return value
    return clean_text(value)


def exception_data(exc):
    # Stack locations without source lines or locals, which can contain secrets.
    chain, seen = [], set()
    while exc is not None and id(exc) not in seen and len(chain) < 6:
        seen.add(id(exc))
        chain.append(
            {
                "type": type(exc).__name__,
                "message": str(exc),
                "frames":
                    [
                        {
                            "file": f.filename,
                            "line": f.lineno,
                            "function": f.name
                        } for f in traceback.extract_tb(exc.__traceback__)[-20:]],
                "http_status": getattr(exc, "status", getattr(exc, "code", None)),
                "retry_after": (getattr(exc, "headers", None) or {}).get("Retry-After")
            }
        )
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return chain


def file_exists(path):
    """An unavailable diagnostic stat must never replace the original error."""
    try: return path is not None and Path(path).is_file()
    except (OSError, ValueError): return None


class DisabledDiagnostics:
    enabled = False
    decision = None
    def event(self, component, event, **fields): pass
    def error(self, component, event, exc, **fields): pass
    def line(self, line): pass


DISABLED = DisabledDiagnostics()


class Diagnostics(DisabledDiagnostics):
    enabled = True

    def __init__(self, root=None):
        root = Path(root) if root is not None else diagnostic_root()
        self.run_id = uuid.uuid4().hex
        self.folder = (root / (datetime.now().astimezone().strftime("%Y-%m-%d_%H-%M-%S-%f_") + self.run_id[:8])).resolve()
        self.handles = {}
        self.failed = False
        self.decision = None
        self.started = time.monotonic()
        # Initial failure is fatal, before any download starts.
        try:
            self.folder.mkdir(parents=True, exist_ok=False)
            self.handles["app"] = (self.folder / "app.log").open("x", encoding="utf-8")
            self._write(
                "app",
                "started", {"python": platform.python_version(), "versions": self.versions()})
        except OSError:
            self.close()
            raise

    @staticmethod
    def versions():
        from . import __version__
        result = {"SongDownloader": __version__}
        for package in ("shazamio", "mutagen", "aiohttp", "aiohttp-retry"):
            try:
                result[package] = version(package)
            except PackageNotFoundError:
                result[package] = "nicht installiert"
        return result

    def _write(self, component, event, fields):
        if component not in self.handles:
            filename = component + (".jsonl" if component in {"recognition", "metadata"} else ".log")
            self.handles[component] = (self.folder / filename).open("x", encoding="utf-8")
        record = {
            "event": event,
            "time": datetime.now().astimezone().isoformat(),
            "elapsed": time.monotonic() - self.started,
            "run_id": self.run_id, **fields
        }
        handle = self.handles[component]
        handle.write(json.dumps(bounded(record), ensure_ascii=False) + "\n")
        handle.flush()

    def event(self, component, event, **fields):
        if event == "decision": self.decision = fields.get("decision")
        if self.failed: return

        try: self._write(component, event, fields)
        except Exception as exc:
            self.failed = True
            try: self._write("app", "diagnostics_incomplete", {"error": str(exc)})
            except Exception: pass
            print("Warnung: Diagnoseaufzeichnung unvollständig; der normale Ablauf wird fortgesetzt.", file=sys.stderr)

    def error(self, component, event, exc, **fields):
        try: details = exception_data(exc)
        except Exception: details = [{"type": type(exc).__name__, "details": "nicht verfügbar"}]
        self.event(component, event, exceptions=details, **fields)

    def tool_versions(self, tools):
        from .tools import options
        for name, path in tools.items():
            try:
                result = subprocess.run(
                    [path, "-version" if name == "ffmpeg" else "--version"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=5,
                    **options(hidden=True)
                )
                self.event(
                    "app",
                    "tool_version",
                    tool=name,
                    path=path,
                    exitcode=result.returncode,
                    version=(result.stdout or result.stderr).splitlines()[:1]
                )
            except Exception as exc: self.error(
                "app",
                "tool_version_unavailable",
                exc,
                tool=name,
                path=path
            )

    def line(self, line):
        self.event(
            "download",
            "output",
            message=line.rstrip()
        )

        if "has already been downloaded" in line or "already in target format" in line:
            self.event(
                "download",
                "existing_audio_reused",
                evidence=line.rstrip()
            )

    def finish(self, outcome, code, **fields):
        self.event(
            "app",
            "finished",
            outcome=outcome,
            exitcode=code,
            elapsed=time.monotonic() - self.started,
            incomplete=self.failed,
            **fields
        )

        self.close()
        print(f"Diagnoseordner{' (unvollständig)' if self.failed else ''}: {self.folder}", flush=True)

    def close(self):
        for handle in self.handles.values():
            try: handle.close()
            except (OSError, ValueError):
                if not self.failed:
                    self.failed = True
                    print("Warnung: Diagnoseaufzeichnung konnte nicht vollständig geschlossen werden.", file=sys.stderr)
