"""Width-aware console text and optional color on compatible output streams."""
from contextlib import contextmanager
import os
import re
import shutil
import sys
import unicodedata


def strip_escapes(text):
    """Remove ANSI control sequences from terminal output and local diagnostics."""
    return re.sub(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|"
                  r"(?:\x1b\]|\x9d).*?(?:\x07|\x1b\\|\x9c|$)", "", text, flags=re.S)


def display(value):
    text = strip_escapes(str(value if value not in (None, "") else "nicht gefunden"))
    return "".join(char if char.isprintable() else " " for char in text)


def columns(text):
    # Conservative widths: combining marks occupy no additional cell, CJK two.
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def wrap(text, width, *, word_boundaries=False):
    lines, line, used = [], "", 0
    for char in display(text):
        size = columns(char)
        if used + size > width and line:
            end = line.rfind(" ") + 1 if word_boundaries else 0
            if end <= len(line) - len(line.lstrip()) or end == len(line):
                end = len(line)
            lines.append(line[:end])
            line = line[end:]
            used = columns(line)
        line += char
        used += size
    return lines + [line]


def terminal_width(stream):
    try:
        return max(20, os.get_terminal_size(stream.fileno()).columns - 1)
    except (AttributeError, OSError, ValueError):
        return max(20, shutil.get_terminal_size((80, 24)).columns - 1)


@contextmanager
def windows_foreground(stream, color):
    import ctypes
    from ctypes import wintypes
    import msvcrt

    coord = wintypes.SHORT * 2

    class BufferInfo(ctypes.Structure):
        _fields_ = [
            ("size", coord), ("cursor", coord),
            ("attributes", wintypes.WORD), ("window", wintypes.SMALL_RECT),
            ("maximum", coord),
        ]

    try:
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno()))
    except (AttributeError, OSError, ValueError):
        yield False
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    info = BufferInfo()
    if not kernel.GetConsoleScreenBufferInfo(handle, ctypes.byref(info)):
        yield False
        return
    # Change only the foreground nibble and retain the active background.
    changed = kernel.SetConsoleTextAttribute(handle, (info.attributes & ~0xF) | color)
    try:
        yield bool(changed)
    finally:
        if changed:
            kernel.SetConsoleTextAttribute(handle, info.attributes)


COLORS = {"phase": (36, 3), "success": (32, 2), "warning": (33, 6), "error": (31, 4)}


def write_color(stream, text, tone):
    """Write text in the requested color when this stream supports it."""
    if "NO_COLOR" in os.environ or os.environ.get("TERM") == "dumb" or not stream.isatty():
        return False
    ansi, windows = COLORS[tone]
    if os.name == "nt":
        stream.flush()
        with windows_foreground(stream, windows) as enabled:
            if enabled:
                stream.write(text)
                stream.flush()
            return enabled
    elif os.environ.get("TERM"):
        stream.write(f"\x1b[{ansi}m{text}\x1b[39m")
        return True
    return False


def write_accent(stream, tone):
    if write_color(stream, ">", tone):
        stream.write(" ")


def write_lines(*lines, stream=None, tone=None):
    """Wrap display text and accent the first line without changing text contrast."""
    stream = sys.stdout if stream is None else stream
    width = terminal_width(stream) - 2 if stream.isatty() else None
    for index, line in enumerate(lines):
        if not line:
            print(file=stream)
            continue
        text = "\n  ".join(wrap(line, width, word_boundaries=True)) if width else display(line)
        if index == 0 and tone:
            write_accent(stream, tone)
        print(text, file=stream)
    stream.flush()
