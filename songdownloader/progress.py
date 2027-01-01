"""A single ASCII progress line, without terminal dependencies."""
import json
import math
import sys

from .diagnostics import clean_text
from .terminal import strip_escapes, terminal_width, write_lines

PREFIX = "__SONGDL_PROGRESS__"
TEMPLATE = (
        'download:' + PREFIX + '{"status":%(progress.status)j,'
        '"downloaded":%(progress.downloaded_bytes)j,'
        '"total":%(progress.total_bytes,progress.total_bytes_estimate)j,'
        '"speed":%(progress.speed)j,"eta":%(progress.eta)j}'
)


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) and result >= 0 else None
    except (TypeError, ValueError): return None


class DownloadProgress:
    def __init__(self, stream=None, *, interactive=None, messages=True):
        self.stream = stream if stream is not None else sys.stdout
        self.interactive = self.stream.isatty() if interactive is None else interactive
        self.width = 0
        self.messages = messages
        self.finished = False
        self.converting = False
        self.invalid_reported = False
        self.warning_lines = 0

    def close(self):
        if self.width:
            self.stream.write("\n")
            self.stream.flush()
            self.width = 0

    def start_conversion(self):
        if not self.converting:
            self.converting = True
            self.notice("In MP3 konvertieren", tone="phase")

    def line(self, line):
        line = strip_escapes(line).rstrip("\r\n")
        if not line.startswith(PREFIX):
            stripped = line.lstrip()
            if stripped.startswith("ERROR:"):
                self.warning_lines = 0
                return
            if stripped.startswith("[ExtractAudio]"):
                self.start_conversion()
            warning = stripped.startswith("WARNING:")
            continuation = self.warning_lines and line != stripped and bool(stripped)
            detail = self.messages and stripped.startswith((
                "[info]", "[download] Destination:", "[ExtractAudio]", "[Fixup",
            )) and not any(term in stripped.casefold() for term in ("error", "failed", "timed out"))
            if warning:
                self.warning_lines = 3
            elif continuation:
                self.warning_lines -= 1

            else:
                self.warning_lines = 0
            if warning or continuation or detail:
                self.notice(line, tone="warning" if warning else None)
            return
        try:
            progress = json.loads(line[len(PREFIX):])
            if not isinstance(progress, dict): raise ValueError
        except ValueError:
            if not self.invalid_reported:
                self.invalid_reported = True
                self.close()
                write_lines("Download-Fortschritt vorübergehend nicht lesbar.", stream=self.stream, tone="warning")
            return

        self.update(
            number(progress.get("downloaded")), number(progress.get("total")), number(progress.get("eta")),
            finished=progress.get("status") == "finished"
        )

    def notice(self, message, *, tone=None):
        self.close()
        write_lines(clean_text(message), stream=self.stream, tone=tone)

    def update(self, downloaded, total, eta=None, *, finished=False):
        self.warning_lines = 0
        if self.finished: return
        self.finished = finished

        if not self.interactive:
            if finished:
                size = f" ({downloaded / 1048576:.1f} MiB)" if downloaded is not None else ""
                print(f"Download abgeschlossen{size}.", file=self.stream, flush=True)
            return

        columns = terminal_width(self.stream)
        size = f"{downloaded / 1048576:.1f}" if downloaded is not None else "?"
        if total and downloaded is not None:
            fraction = 1 if finished else min(downloaded / total, 1)
            length = min(24, max(4, columns - 45))
            filled = int(fraction * length)
            text = f"Download [{'#' * filled}{'-' * (length - filled)}] {fraction:5.1%}"
            text += f" | {size}/{total / 1048576:.1f} MiB"
        else: text = f"Download | {size} MiB"  # Unknown totals must not produce a fake percentage.

        if eta is not None and not finished: text += f" | Rest: {int(eta)} s"
        text = text[:columns]

        # Padding at the previous (wider) size would wrap onto more rows after
        # shrinking. Erase only within the current output stream's width.
        self.stream.write("\r" + text + " " * max(0, min(self.width, columns) - len(text)))
        self.stream.flush()
        self.width = len(text)
        if finished: self.close()
