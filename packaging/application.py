"""Console entry point for the Windows bundle."""
import ctypes
import sys

from songdownloader.cli import main


if __name__ == "__main__":
    # Do not inject the frozen runtime's DLL search directory into media tools.
    if not ctypes.windll.kernel32.SetDllDirectoryW(None):
        raise ctypes.WinError()
    if sys.argv[1:] == ["--check-bundle"]:
        from songdownloader.bundle_check import check_runtime
        check_runtime()
    elif len(sys.argv) == 4 and sys.argv[1] == "--maintenance-worker":
        from songdownloader.installed_maintenance import worker
        raise SystemExit(worker(*sys.argv[2:]))
    else:
        raise SystemExit(main())
