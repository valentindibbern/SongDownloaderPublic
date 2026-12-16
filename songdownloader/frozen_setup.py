"""Install an already verified application folder without downloading components."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from . import __version__
from .console import interactive_terminal
from .installation import user_directory
from .maintenance import (RECEIPT, cleanup, idle, inventory, owned_root, preview,
                          remove_files, safe, slot_files)
from .setup_windows import OWNER, path_entries, read_json, registry_path, set_registry_path, write_json


@contextmanager
def maintenance_lock():
    """Serialize both setup routes, uninstall and cleanup in the Windows session."""
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    api.CreateMutexW.restype = wintypes.HANDLE
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = api.CreateMutexW(None, False, r"Local\SongDownloader-Maintenance")
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            raise OSError("Another setup or maintenance operation is in progress.")
        yield
    finally:
        api.CloseHandle(handle)


def approve():
    if not interactive_terminal():
        raise ValueError("An interactive Windows console is required.")
    try:
        return input("Apply exactly these changes? [y/N] ").strip().lower() in {"y", "yes", "j", "ja"}
    except EOFError:
        return False


def platform_check():
    arch = os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE")
    if os.name != "nt" or arch != "AMD64" or sys.getwindowsversion().major < 10:
        raise ValueError("Requires Windows 10/11 x64.")
    if ".EXE" not in os.environ.get("PATHEXT", "").upper().split(";"):
        raise ValueError("PATHEXT must contain .EXE for sd discovery.")


def conflicts(folder, user_path):
    for directory in path_entries(os.environ["PATH"] + ";" + user_path):
        for extension in [*os.environ["PATHEXT"].split(";"), ".ps1", ""]:
            candidate = Path(directory) / ("sd" + extension)
            if candidate != folder / "sd.exe" and candidate.is_file():
                raise ValueError(f"Another sd command exists. Resolve it first: {candidate}")


def check_payload(payload, record):
    if (record["owner"] != OWNER or record["version"] != __version__ or
            record["target"] != "windows-x86_64" or "sd.exe" not in record["files"] or
            inventory(payload) != record["files"]):
        raise ValueError(f"Unexpected bundle version, architecture or checksums: {payload}")


def verify(folder):
    exe = folder / "sd.exe"
    output = subprocess.check_output([exe, "--version"], timeout=45).decode().strip()
    if output != f"SongDownloader {__version__}":
        raise ValueError(f"Unexpected application version: {output}")
    subprocess.run([exe, "--check-bundle"], check=True, timeout=180)


def installed(root):
    owned_root(root)
    folder = root / "bin"
    marker = safe(folder / RECEIPT)
    if any(safe(root / item).exists() for item in ("active.txt", "launcher.sha256", "registration.json")):
        raise ValueError("Source installation detected. Use its own uninstall script before switching.")
    if marker.exists():
        record = read_json(marker)
        if record["owner"] != OWNER or "sd.exe" not in record["files"] or type(record["path_added"]) is not bool:
            raise ValueError(f"Unowned installation: {folder}")
        return record
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"Unowned files retained. Inspect before installing: {folder}")
    return None


def register(value, folder):
    if os.path.normcase(str(folder)) in path_entries(value):
        return value
    return value + (";" if value else "") + str(folder)


def unregister(value, folder):
    entries = value.split(";")
    for index in reversed(range(len(entries))):
        if entries[index] == str(folder):
            del entries[index]
            break
    return ";".join(entries)


def activate(root, stage, retired, previous, path, getter, setter):
    """Swap verified directories on the same volume. Restore on startup/PATH errors."""
    folder = root / "bin"
    old, kind = path
    new = register(old, folder)
    if previous:
        retired.parent.mkdir(exist_ok=True)
    elif folder.exists():
        folder.rmdir()  # only an empty directory can be reused
    try:
        if previous:
            folder.rename(retired)
        stage.rename(folder)
        subprocess.run([folder / "sd.exe", "--version"], check=True, timeout=45)
        if getter() != path:
            raise ValueError("User PATH changed during startup. Review again.")
        if new != old:
            setter(new, kind)
    except BaseException:
        if not stage.exists() and folder.exists():
            folder.rename(stage)
        if previous and retired.exists():
            retired.rename(folder)
        raise


def install(root, payload, record, *, get_path=registry_path, set_path=set_registry_path, consent=approve):
    folder = root / "bin"
    previous = installed(root)
    path = get_path()
    conflicts(folder, path[0])
    check_payload(payload, record)
    retired = safe(root / "retired" / uuid.uuid4().hex)
    stage = safe(root / ("stage-" + uuid.uuid4().hex))
    if previous:
        if tuple(map(int, record["version"].split("."))) < tuple(map(int, previous["version"].split("."))):
            raise ValueError("Downgrade refused. Use a current build.")
        verify_current(folder, previous)
    added = register(path[0], folder) != path[0]
    if previous and not added and all(previous[k] == record[k] for k in record):
        verify(folder)
        print(f"Already installed and verified: {folder / 'sd.exe'}")
        return 0
    required = sum(p.stat().st_size for p in payload.rglob("*") if p.is_file())
    if shutil.disk_usage(root if root.exists() else root.parent).free < required + 64 * 1024**2:
        raise OSError(f"Insufficient free space for {required} bytes plus 64 MiB under {root}")
    if previous:
        print(f"Current {previous['version']} ({previous['source']}). Retain previous folder at {retired}")
    print(f"Install {record['version']} ({record['source']}) offline. Stage {required} bytes at {stage}.")
    print(f"Activate {folder / 'sd.exe'}. {'Add to' if added else 'Keep in'} user PATH: {folder}")
    print(f"Preserve settings at {user_directory('APPDATA') / 'songdl.local.json'}, music and logs.")
    if not consent():
        return 1
    if installed(root) != previous:
        raise ValueError("Installation changed during preview.")
    if not root.exists():
        root.mkdir()
        write_json(root / "owner.json", OWNER)
    shutil.copytree(payload, stage)
    check_payload(stage, record)
    verify(stage)
    receipt = dict(record, path_added=added or bool(previous and previous["path_added"]))
    write_json(stage / RECEIPT, receipt)
    idle(root)
    if installed(root) != previous or get_path() != path:
        raise ValueError(f"Installation or PATH changed. Verified files retained at {stage}")
    conflicts(folder, path[0])
    if previous:
        verify_current(folder, previous)
    verify_current(stage, receipt)
    activate(root, stage, retired, previous, path, get_path, set_path)
    print(f"Installed. Restart the terminal host, then run sd --version. Immediate use: {folder / 'sd.exe'}")
    return 0


def verify_current(folder, record):
    files = inventory(folder)
    files.pop(RECEIPT)
    if files != record["files"] or read_json(folder / RECEIPT) != record:
        raise ValueError(f"Changed, missing or unknown files retained under {folder}. Inspect before updating.")


def uninstall(root):
    if not root.exists() or not safe(root / "bin" / RECEIPT).exists():
        print("No active standalone installation.")
        return 0
    record = installed(root)
    folder = root / "bin"
    marker = folder / RECEIPT
    items = slot_files(folder, marker, record["files"], missing_ok=True)
    path = registry_path()
    new = unregister(path[0], folder) if record["path_added"] else path[0]
    preview(items)
    print(f"{'Remove own entry from' if new != path[0] else 'Keep'} user PATH: {folder}")
    if not approve():
        return 1
    idle(root)
    if (installed(root) != record or registry_path() != path or
            slot_files(folder, marker, record["files"], missing_ok=True) != items):
        raise ValueError("Uninstall proposal changed. Review again.")
    if new != path[0]:
        set_registry_path(new, path[1])
    remove_files(items)
    for directory in sorted({d for item in items for d in item.path.parents if d.is_relative_to(folder)},
                            key=lambda d: len(d.parts), reverse=True):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
    print("Uninstalled. Restart the terminal host. Retired versions remain until separate cleanup.")
    return 0


def main():
    parser = argparse.ArgumentParser(description="SongDownloader offline Windows setup", allow_abbrev=False)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--uninstall", action="store_true", help="remove the active standalone installation")
    actions.add_argument("--cleanup", action="store_true", help="review inactive versions and cached downloads")
    actions.add_argument("--verify", action="store_true", help="check embedded files and run offline startup tests")
    args = parser.parse_args()
    try:
        platform_check()
        base = Path(sys._MEIPASS)
        payload = base / "payload"
        if args.verify:
            check_payload(payload, read_json(base / "inventory.json"))
            verify(payload)
            return 0
        root = user_directory("LOCALAPPDATA")
        with maintenance_lock():
            if args.uninstall:
                return uninstall(root)
            if args.cleanup:
                return cleanup(root, read_json(payload / "_internal/manifest.json"), approve)
            if not interactive_terminal():
                raise ValueError("An interactive Windows console is required.")
            return install(root, payload, read_json(base / "inventory.json"))
    except (Exception, KeyboardInterrupt) as error:
        print(f"Setup incomplete: {error}. Inspect retained files under {os.environ.get('LOCALAPPDATA')}\\SongDownloader "
              "before retrying.", file=sys.stderr)
        return 130 if isinstance(error, KeyboardInterrupt) else 1
