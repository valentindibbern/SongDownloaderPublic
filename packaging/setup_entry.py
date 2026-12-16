import ctypes

from songdownloader.frozen_setup import main

if __name__ == "__main__":
    if not ctypes.windll.kernel32.SetDllDirectoryW(None):
        raise ctypes.WinError()
    raise SystemExit(main())
