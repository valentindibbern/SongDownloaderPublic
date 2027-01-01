"""Dispatch installed maintenance outside the Windows executable's locked directory."""
from dataclasses import asdict, dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

from . import __version__
from .diagnostics import clean_text
from .frozen_setup import approve, platform_check
from .installation import PROJECT, user_directory
from .maintenance import RECEIPT, idle, owned_root, safe
from .public_update import Asset, LIMIT, extract_source, download, local_asset, newest_release, release_asset, version_key
from .setup_windows import OWNER, checked, digest, read_json, write_json


@dataclass(frozen=True)
class Installed:
    route: str
    version: str
    marker: str


def powershell():
    return Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"


def identify(root):
    owned_root(root)
    launcher = safe(root / "bin/sd.exe")
    receipt = safe(root / "bin" / RECEIPT)
    active = safe(root / "active.txt")
    checksum = safe(root / "launcher.sha256")
    registration = safe(root / "registration.json")
    if receipt.is_file() and not any(path.exists() for path in (active, checksum, registration)):
        record = read_json(receipt)
        if record["owner"] != OWNER or digest(launcher) != record["files"]["sd.exe"]:
            raise ValueError("Standalone launcher or ownership has changed.")
        version_key(record["version"])
        return Installed("standalone", record["version"], digest(receipt))
    if not receipt.exists() and active.is_file() and checksum.is_file() and registration.is_file():
        slot = safe(Path(active.read_text(encoding="utf-8-sig").strip()))
        if slot.parent != root / "versions" or not re.fullmatch(r"[a-f0-9]{32}", slot.name, re.I):
            raise ValueError("Invalid active source installation path.")
        if digest(launcher) != checksum.read_text(encoding="ascii").strip():
            raise ValueError("Source launcher checksum has changed.")
        import tomllib

        with safe(slot / "app/pyproject.toml").open("rb") as project:
            version = tomllib.load(project)["project"]["version"]
        version_key(version)
        return Installed("source", version, digest(active))
    raise ValueError("No verified active installation. See the maintenance guide for manual setup.")


def copy_runtime(stage, route, root):
    runtime = stage / "runtime"
    if route == "standalone":
        folder = root / "bin"
        from .maintenance import checked_files, matching

        files = read_json(folder / RECEIPT)["files"]
        for source, checksum in checked_files(folder, files):
            relative = source.relative_to(folder)
            if relative.parts[:2] == ("_internal", "tools"):
                continue
            matching(source, checksum)
            target = runtime / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            matching(target, checksum)
        return runtime / "_internal/maintenance-console.ps1"

    base = safe(Path(sys.base_prefix))
    if not base.is_relative_to(root / "python"):
        raise ValueError("Expected the installation's private Python runtime.")

    def validated_entries(directory, entries):
        for name in entries:
            safe(Path(directory) / name)
        return {name for name in entries if name in {"site-packages", "__pycache__", "Scripts"}}

    shutil.copytree(base, runtime, ignore=validated_entries)
    package = stage / "songdownloader"
    package.mkdir()
    for file in (PROJECT / "songdownloader").glob("*.py"):
        shutil.copyfile(safe(file), package / file.name)
    supervisor = stage / "maintenance-console.ps1"
    shutil.copyfile(safe(PROJECT / "scripts/maintenance-console.ps1"), supervisor)
    return supervisor


def start(action, package=None):
    stage = None
    try:
        platform_check()
        root = user_directory("LOCALAPPDATA")
        current = identify(root)
        active_executable = (Path(sys.executable).resolve() == root / "bin/sd.exe"
                             if current.route == "standalone"
                             else PROJECT == Path((root / "active.txt").read_text(encoding="utf-8-sig").strip()) / "app")
        if not active_executable or current.version != __version__:
            raise ValueError("Run maintenance using the installed sd command.")
        local = safe(Path(package).absolute()) if package else None
        asset = None
        if local is not None:
            from .console import interactive_terminal

            if not interactive_terminal():
                raise ValueError("An interactive Windows console is required.")
            version = local_asset(local, current.route)
            size = local.stat().st_size
            if version_key(version) <= version_key(current.version) or not 0 < size <= LIMIT:
                raise ValueError("Expected a newer release package with a supported size.")
            checksum = input("SHA-256 from the trusted release information: ").strip().lower()
            if not re.fullmatch(r"[a-f0-9]{64}", checksum) or digest(local) != checksum:
                raise ValueError("The supplied SHA-256 does not match the release package.")
            asset = Asset(version, local.name, size, checksum, "")
        elif action == "update":
            release = newest_release()
            if version_key(release["tag_name"][1:]) <= version_key(current.version):
                print(f"SongDownloader {current.version} is current.")
                return 0
            asset = release_asset(release, current.route)
        temp = Path(os.environ.get("TEMP", ""))
        if not temp.is_absolute():
            raise ValueError("TEMP must name an absolute Windows directory.")
        candidate = safe(temp / f"SongDownloader-maintenance-{uuid.uuid4().hex}")
        if candidate.is_relative_to(root) or candidate.is_relative_to(user_directory("APPDATA")):
            raise ValueError("The temporary maintenance location must be outside the installation.")
        print(f"Open a separate maintenance console for SongDownloader {current.version}.")
        if asset:
            print(f"Selected release {asset.version}, {asset.name} ({asset.size} bytes).")
            print(f"{'Copy' if local else 'Download'} the verified package to: {candidate / 'package' / asset.name}")
            if current.route == "source":
                print(f"Extract verified source to: {candidate / 'source'}")
                print("Source setup may download pinned prerequisites and requires 2 GB free.")
            print(f"The installer separately previews activation under: {root}")
        print(f"Temporary maintenance files: {candidate}")
        if not approve():
            return 1
        safe(candidate).mkdir()
        stage = candidate
        supervisor = copy_runtime(stage, current.route, root)
        request_file = stage / "request.json"
        write_json(request_file, {"action": action, "installed": asdict(current),
                   "asset": asdict(asset) if asset else None, "package": str(local) if local else None})
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        subprocess.Popen([powershell(), "-NoProfile", "-File", supervisor, "-Stage", stage,
                          "-RequestDigest", digest(request_file)],
                         creationflags=subprocess.CREATE_NEW_CONSOLE, env=env, cwd=stage.parent)
        print("Maintenance handed off. The separate console reports the final result.")
        return 3
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, EOFError, KeyboardInterrupt) as error:
        return report_error(error, stage)


def report_error(error, stage=None):
    print(f"Maintenance incomplete: {clean_text(str(error))}", file=sys.stderr)
    for note in getattr(error, "__notes__", ()):
        print(clean_text(note), file=sys.stderr)
    if stage is not None:
        print(f"Maintenance files: {stage}", file=sys.stderr)
    return 130 if isinstance(error, KeyboardInterrupt) else 1


def wait_for_managed_exit(root):
    deadline = time.monotonic() + 15
    while True:
        try:
            idle(root)
            return
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.25)


def update(root, stage, current, asset, local):
    package = stage / "package" / asset.name
    source_stage = stage / "source"
    print(f"Update {current.version} -> {asset.version}: {asset.name}")
    if shutil.disk_usage(stage).free < asset.size + 64 * 1024**2:
        raise OSError(f"Insufficient space for the release package under {stage}")
    package.parent.mkdir()
    download(asset, package, local)
    if identify(root) != current:
        raise ValueError("The installed version changed after review. Start the update again.")
    if current.route == "source":
        project = extract_source(package, source_stage, asset.version)
        command = [powershell(), "-NoProfile", "-File", project / "scripts/install-sd.ps1",
                   "-ExpectedActiveDigest", current.marker]
    else:
        # The setup bundle verifies the embedded payload and version before applying it.
        command = [package, "--expected-version", asset.version, "--expected-active-digest", current.marker]
    result = subprocess.run(command, env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
    if result.returncode:
        return 130 if result.returncode in (130, 0xC000013A) else 1
    actual = checked([root / "bin/sd.exe", "--version"], timeout=45).strip()
    if actual != f"SongDownloader {asset.version}":
        raise ValueError(f"Activation did not report the expected version {asset.version}: {actual}")
    return 0


def worker(stage, request_digest):
    try:
        root = user_directory("LOCALAPPDATA")
        stage = safe(Path(stage).absolute())
        if not stage.name.startswith("SongDownloader-maintenance-") or stage.is_relative_to(root):
            raise ValueError("Invalid maintenance staging location.")
        request_file = safe(stage / "request.json")
        if digest(request_file) != request_digest:
            raise ValueError("The maintenance request changed after approval.")
        request = read_json(request_file)
        wait_for_managed_exit(root)
        current = Installed(**request["installed"])
        if identify(root) != current:
            raise ValueError("The installation changed before maintenance started.")
        if request["action"] == "uninstall":
            from .full_uninstall import uninstall_all
            return uninstall_all(root, user_directory("APPDATA"))
        if request["action"] == "update":
            asset = Asset(**request["asset"])
            local = safe(Path(request["package"])) if request["package"] else None
            return update(root, stage, current, asset, local)
        raise ValueError("Unknown maintenance operation.")
    except (Exception, KeyboardInterrupt) as error:
        return report_error(error)


if __name__ == "__main__":
    raise SystemExit(worker(*sys.argv[1:]))
