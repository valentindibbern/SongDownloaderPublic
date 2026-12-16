"""Reject pipes and device handles before reading consent."""
import os
import sys


def interactive_terminal():
    stream = sys.stdin

    if stream is None or not stream.isatty():
        return False

    if os.name != "nt":
        return True
    # Windows CRT also reports NUL as a TTY. Require an actual console input
    # handle so redirected device input cannot start an interactive media run.
    import ctypes
    import msvcrt

    try:
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
        mode = ctypes.c_ulong()
        return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))

    except (OSError, ValueError): return False
