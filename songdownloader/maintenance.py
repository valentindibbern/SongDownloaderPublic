"""Conservative Windows installation inventories and explicit, targeted cleanup."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import subprocess

from .setup_windows import OWNER, digest, read_json, within


RECEIPT = "bundle.json"


def safe(path):
    """Reject reparse points, including links and junctions in existing parents."""
    for item in (path, *path.parents):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Linked installation path: {item}")
    return path


def owned_root(root):
    marker = safe(root / "owner.json")
    if root.exists() and read_json(marker) != OWNER:
        raise ValueError(f"Unowned installation: {root}")


def inventory(folder):
    files = {}
    for path in sorted(folder.rglob("*")):
        if safe(path).is_file():
            files[path.relative_to(folder).as_posix()] = digest(path)
    return files


def checked_files(folder, files):
    if not isinstance(files, dict) or not files:
        raise ValueError(f"Invalid inventory: {folder}")
    for name, checksum in files.items():
        path = within(folder / name, folder)
        if (not name or path.relative_to(folder).as_posix() != name or ":" in name
                or any(part.endswith((" ", ".")) for part in name.split("/"))
                or not re.fullmatch("[0-9a-f]{64}", checksum)):
            raise ValueError(f"Invalid inventory entry: {name}")
        yield safe(path), checksum


def idle(root):
    """Use a fixed read-only command. No path or other input is evaluated as code."""
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    probe = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command",
                            "$ErrorActionPreference='Stop'; "
                            "if (Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and "
                            "$_.ExecutablePath.StartsWith($env:SD_CHECK_ROOT, [StringComparison]::OrdinalIgnoreCase) }) "
                            "{ exit 3 }"], env={**os.environ, "SD_CHECK_ROOT": str(root) + os.sep}, timeout=30)
    if probe.returncode:
        raise OSError(f"Managed program running or process check failed ({probe.returncode}). Close it and retry.")


@dataclass(frozen=True)
class Removal:
    path: Path
    checksum: str
    size: int


def matching(path, checksum):
    if safe(path).is_file() and digest(path) == checksum:
        return Removal(path, checksum, path.stat().st_size)
    raise ValueError(f"Changed or missing file retained: {path}")


def slot_files(slot, marker, files, *, missing_ok=False):
    result = []
    for path, checksum in checked_files(slot, files):
        if missing_ok and not path.exists():
            continue
        result.append(matching(path, checksum))
    result.append(matching(marker, digest(marker)))
    return result


def cleanup_candidates(root, manifest):
    """Only retired, checksummed deployments and verified manifest downloads qualify."""
    owned_root(root)
    result = []
    active = safe(root / "active.txt")
    current = None
    if active.exists():
        current = safe(Path(active.read_text(encoding="utf-8-sig").strip()))
        if (current.parent != root / "versions" or not current.is_dir()
                or not re.fullmatch("[0-9a-f]{32}", current.name, re.IGNORECASE)):
            raise ValueError(f"Cannot identify active source installation: {current}")
    for parent, marker_name in (("retired", RECEIPT), ("versions", "checksums.json")):
        base = safe(root / parent)
        if not base.is_dir():
            continue
        for slot in sorted(base.iterdir()):
            if not re.fullmatch("[0-9a-f]{32}", slot.name) or slot == current:
                continue
            marker = safe(slot / marker_name)
            if not marker.is_file():
                continue
            try:
                record = read_json(marker)
                if record["owner"] != OWNER:
                    continue
                result.extend(slot_files(slot, marker, record["files"], missing_ok=True))
            except (ValueError, OSError, KeyError, TypeError) as error:
                print(f"Retaining {slot}: {error}")
    for tool in manifest["tools"].values():
        key = tool["sha256"]
        if not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError("Invalid download digest")
        item = safe(root / "cache/downloads" / key)
        if item.is_file() and digest(item) == key:
            result.append(matching(item, key))
    return tuple(result)


def remove_files(items):
    """A failed delete leaves the inventory last, so a retry can identify remaining files."""
    for item in items:
        matching(item.path, item.checksum)
        item.path.unlink()


def preview(items):
    for item in items:
        print(f"Remove {item.path} ({item.size} bytes)")
    print(f"{len(items)} files, {sum(item.size for item in items)} bytes. "
          "Keep music, settings, logs, shared caches, managed Python and unknown files.")


def cleanup(root, manifest, approve):
    items = cleanup_candidates(root, manifest)
    if not items:
        print("No verified inactive files or managed downloads to remove.")
        return 0
    preview(items)
    if not approve():
        return 1
    idle(root)
    if cleanup_candidates(root, manifest) != items:
        raise ValueError("Cleanup proposal changed. Review again.")
    remove_files(items)
    print("Cleanup complete. Empty directories retained.")
    return 0
