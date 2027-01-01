"""Enumerate and remove identifiable per-user installation data."""
from dataclasses import dataclass
import re

from .frozen_setup import approve, maintenance_lock, unregister
from .maintenance import RECEIPT, checked_files, idle, matching, owned_root, remove_files, safe
from .setup_windows import OWNER, PRIVATE, digest, read_json, registry_path, set_registry_path, within


SLOT = re.compile(r"[a-f0-9]{32}", re.IGNORECASE)
LOG_RUN = re.compile(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}-\d{6}_[a-f0-9]{8}")
LOG_NAMES = {"app.log", "recognition.jsonl", "metadata.jsonl", "download.log", "environment.log"}


def existing_children(path):
    return sorted(safe(path).iterdir()) if path.is_dir() else []


@dataclass(frozen=True)
class Proposal:
    files: tuple
    directories: tuple
    retained: tuple
    path: tuple
    updated_path: str


def plan(root, config, path):
    owned_root(root)
    files, markers, directories, retained = {}, {}, set(), set()
    if not root.exists():
        return Proposal((), (), (config,) if config.exists() else (), path, path[0])

    def collect(file, expected=None, *, marker=False):
        safe(file)
        if not file.exists():
            return
        if marker and file in files:
            raise ValueError(f"Inventory includes its own control file: {file}")
        try:
            item = matching(file, expected or digest(file))
        except (OSError, ValueError):
            retained.add(file)
            return
        (markers if marker else files)[file] = item
        boundary = config if file.is_relative_to(config) else root
        directories.update(parent for parent in file.parents if parent.is_relative_to(boundary))

    def receipt(folder, marker):
        record = read_json(safe(marker))
        if record["owner"] != OWNER:
            raise ValueError(f"Invalid inventory owner: {marker}")
        unresolved = len(retained)
        for file, checksum in checked_files(folder, record["files"]) if record["files"] else ():
            collect(file, checksum)
        if len(retained) == unresolved:
            collect(marker, marker=True)
        else:
            retained.add(marker)
        return record

    bin_dir = root / "bin"
    active_receipt = safe(bin_dir / RECEIPT)
    active = safe(root / "active.txt")
    registration = safe(root / "registration.json")
    launcher_hash = safe(root / "launcher.sha256")
    if active_receipt.exists() and any(item.exists() for item in (active, registration, launcher_hash)):
        raise ValueError("Conflicting installation ownership records.")
    path_added = False
    if active_receipt.exists():
        record = receipt(bin_dir, active_receipt)
        if "sd.exe" not in record["files"] or type(record["path_added"]) is not bool:
            raise ValueError(f"Invalid standalone receipt: {active_receipt}")
        path_added = record["path_added"]
    else:
        if launcher_hash.exists():
            checksum = launcher_hash.read_text(encoding="ascii").strip()
            if not re.fullmatch(r"[a-f0-9]{64}", checksum):
                raise ValueError(f"Invalid launcher checksum: {launcher_hash}")
            collect(bin_dir / "sd.exe", checksum)
        if registration.exists():
            path_added = read_json(registration)["path_added"]
            if type(path_added) is not bool:
                raise ValueError(f"Invalid PATH ownership: {registration}")
        for marker in (active, launcher_hash, registration):
            collect(marker, marker=True)

    for slot in existing_children(root / "versions"):
        if not SLOT.fullmatch(slot.name) or not safe(slot).is_dir():
            continue
        checksums, legacy = safe(slot / "checksums.json"), safe(slot / "owned.json")
        if checksums.exists():
            receipt(slot, checksums)
        elif legacy.exists():
            # Historic source slots carry a path inventory without hashes.
            names = read_json(legacy)
            for file, _ in checked_files(slot, dict.fromkeys(names, "0" * 64)):
                collect(file)
            collect(legacy, marker=True)
    for folder in existing_children(root / "retired"):
        if SLOT.fullmatch(folder.name) and safe(folder / RECEIPT).is_file():
            receipt(folder, folder / RECEIPT)
    for folder in existing_children(root):
        if folder.name.startswith("stage-") and SLOT.fullmatch(folder.name[6:]) and safe(folder / RECEIPT).is_file():
            receipt(folder, folder / RECEIPT)

    private = safe(root / PRIVATE)
    if private.exists():
        record = read_json(private)
        if any(name.split("/")[0] not in ("cache", "python") for name in record["files"]):
            raise ValueError(f"Invalid private files inventory: {private}")
        receipt(root, private)
        for name in record["directories"]:
            if name.split("/")[0] not in ("cache", "python"):
                raise ValueError(f"Invalid private directory inventory: {private}")
            directory = safe(within(root / name, root))
            if directory.is_dir():
                directories.add(directory)

    collect(config / "songdl.local.json")
    for file in existing_children(config):
        if re.fullmatch(r"\.songdl-config-(?:backup|work)-[a-f0-9]{32}\.json", file.name) and safe(file).is_file():
            collect(file)
    for run in existing_children(root / "logs"):
        if LOG_RUN.fullmatch(run.name) and safe(run / "app.log").is_file():
            for file in existing_children(run):
                if file.name in LOG_NAMES and file.is_file():
                    collect(file, marker=file.name == "app.log")
    owner = root / "owner.json"
    collect(owner, marker=True)
    for directory in (bin_dir, root / "logs", root / "retired", root / "versions"):
        if safe(directory).is_dir():
            directories.add(directory)
    # Keep the root marker while unidentified files remain, so a later run can retry safely.
    for boundary in (root, config):
        if not safe(boundary).is_dir():
            continue
        directories.add(boundary)
        pending = [boundary]
        while pending:
            folder = pending.pop()
            for child in folder.iterdir():
                try:
                    safe(child)
                except ValueError:
                    retained.add(child)
                    continue
                if child.is_dir() and child in directories:
                    pending.append(child)
                elif child not in files and child not in markers:
                    retained.add(child)
    if any(path.is_relative_to(root) for path in retained):
        markers.pop(owner, None)
    # Inventory and registration records are removed after their payloads. Ownership is last.
    ordered = (*files.values(), *(item for file, item in markers.items() if file != owner),
               *((markers[owner],) if owner in markers else ()))
    return Proposal(ordered, tuple(sorted(directories, key=lambda p: (-len(p.parts), p))),
                    tuple(sorted(retained)), path, unregister(path[0], bin_dir) if path_added else path[0])


def uninstall_all(root, config):
    with maintenance_lock():
        proposal = plan(root, config, registry_path())
        if not proposal.files and proposal.path[0] == proposal.updated_path and not proposal.directories:
            print("No managed SongDownloader installation found.")
            for path in proposal.retained:
                print(f"Retain unidentified data: {path}")
            return 0
        for item in proposal.files:
            print(f"Remove {item.path} ({item.size} bytes)")
        for path in proposal.directories:
            print(f"Remove directory if empty: {path}")
        for path in proposal.retained:
            print(f"Retain unidentified or changed data: {path}")
        if proposal.path[0] != proposal.updated_path:
            print(f"Remove SongDownloader's user PATH entry: {root / 'bin'}")
        print("This removes listed settings and logs. Audio and external settings are preserved.")
        if not approve():
            return 1
        idle(root)
        if plan(root, config, registry_path()) != proposal:
            raise ValueError("Uninstall proposal changed. Review again.")
        path_removed = proposal.path[0] != proposal.updated_path
        if path_removed:
            set_registry_path(proposal.updated_path, proposal.path[1])
        try:
            owner = root / "owner.json"
            remove_files(item for item in proposal.files if item.path != owner)
            for folder in proposal.directories:
                if folder != root and safe(folder).is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            remove_files(item for item in proposal.files if item.path == owner)
            if safe(root).is_dir() and not any(root.iterdir()):
                root.rmdir()
        except (OSError, ValueError, KeyboardInterrupt) as error:
            error.add_note(f"Remaining files under {root} or {config}. User PATH removal applied: {path_removed}.")
            raise
        print("Uninstall complete. Restart the terminal host.")
        return 0
