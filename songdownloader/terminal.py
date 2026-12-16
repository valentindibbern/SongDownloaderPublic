"""Plain terminal text with bounded display widths and no cursor escapes."""
import os
import re
import shutil
import unicodedata


def strip_escapes(text):
    """Remove ANSI control sequences from terminal output and local diagnostics."""
    return re.sub(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|$))", "", text)


def display(value):
    text = strip_escapes(str(value if value not in (None, "") else "nicht gefunden"))
    return "".join(char if char.isprintable() else " " for char in text)


def columns(text):
    # Conservative widths: combining marks occupy no additional cell, CJK two.
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def wrap(text, width):
    lines, line, used = [], "", 0
    for char in display(text):
        size = columns(char)
        if used + size > width and line:
            lines.append(line)
            line, used = "", 0
        line += char
        used += size
    return lines + [line]


def terminal_width(stream):
    try:
        return max(20, os.get_terminal_size(stream.fileno()).columns - 1)
    except (AttributeError, OSError, ValueError):
        return max(20, shutil.get_terminal_size((80, 24)).columns - 1)
