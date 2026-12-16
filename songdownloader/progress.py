"""A single ASCII progress line, without terminal dependencies."""
import json
import math
import sys

from .terminal import display, terminal_width, wrap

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
        self.warning_lines = 0

    def close(self):
        if self.width:
            self.stream.write("\n")
            self.stream.flush()
            self.width = 0

    def line(self, line):
        line = line.rstrip("\r\n")
        if not line.startswith(PREFIX):
            line = display(line) if line else ""
            warning = line.lstrip().startswith(("WARNING:", "ERROR:"))
            if not self.messages and not warning:
                if not (self.warning_lines and line.startswith((" ", "\t")) and line.strip()):
                    self.warning_lines = 0
                    return
                self.warning_lines -= 1

            if warning: self.warning_lines = 3
            self.close()

            if line: print("\n".join(wrap(line, terminal_width(self.stream))), file=self.stream, flush=True)
            return
        try:
            progress = json.loads(line[len(PREFIX):])
            if not isinstance(progress, dict): raise ValueError
        except ValueError:
            self.close()
            print("Download-Fortschritt vorübergehend nicht lesbar.", file=self.stream, flush=True)
            return

        downloaded = number(progress.get("downloaded"))
        total = number(progress.get("total"))
        finished = progress.get("status") == "finished"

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

        eta = number(progress.get("eta"))
        if eta is not None and not finished: text += f" | Rest: {int(eta)} s"
        text = text[:columns]

        # Padding at the previous (wider) size would wrap onto more rows after
        # shrinking. Erase only within the current output stream's width.
        self.stream.write("\r" + text + " " * max(0, min(self.width, columns) - len(text)))
        self.stream.flush()
        self.width = len(text)
        if finished: self.close()
