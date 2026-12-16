"""Windows user installation, invoked by the consent-gated PowerShell bootstrap.

Only the standard library is needed before uv synchronizes the locked project.
"""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import uuid
import zipfile


OWNER = {"owner": "SongDownloader", "schema": 1}


def read_json(path): return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def write_json(path, value): Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")

def within(path, root):
    path, root = Path(os.path.abspath(path)), Path(os.path.abspath(root))
    if not path.is_relative_to(root) or path == root:
        raise ValueError(f"Path outside owned directory: {path}")
    for component in (path, *path.parents):
        if component.is_symlink() or (hasattr(component, "is_junction") and component.is_junction()):
            raise ValueError(f"Linked installation path is not allowed: {component}")
        if component == root: break
    return path


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified_download(record, cache):
    digest = record["sha256"]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Invalid SHA-256 manifest entry")
    if not record["url"].startswith("https://"): raise ValueError("Artifact download requires HTTPS")

    cache.mkdir(parents=True, exist_ok=True)
    target = within(cache / digest, cache)
    if target.exists():
        with target.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == digest: return target
        raise ValueError(f"Cached artifact checksum mismatch; retained: {target}")
    temporary = cache / (digest + "." + uuid.uuid4().hex + ".part")
    with urllib.request.urlopen(record["url"], timeout=60) as response, temporary.open("xb") as output:
        if not response.url.startswith("https://"): raise ValueError("Artifact redirected outside HTTPS")
        size = 0

        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > 512 * 1024 * 1024:
                raise ValueError(f"Artifact exceeds download limit; retained: {temporary}")
            output.write(chunk)
    with temporary.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != digest:
        raise ValueError(f"Artifact checksum mismatch; retained: {temporary}")
    # Atomic, exclusive publication on Windows. Never replace a concurrent file.
    temporary.rename(target)
    return target


def extract_tool(archive, member, destination):
    """Validate the archive, then copy only a named executable; never extractall."""
    with zipfile.ZipFile(archive) as zipped:
        names = set()
        for entry in zipped.infolist():
            path = PurePosixPath(entry.filename.replace("\\", "/"))
            if (
                    path.is_absolute() or
                    ".." in path.parts or
                    ":" in entry.filename or
                    (entry.external_attr >> 16) & 0o170000 == 0o120000
            ): raise ValueError(f"Unsafe archive member: {entry.filename}")

            normalized = str(path).casefold()
            if normalized in names: raise ValueError(f"Duplicate archive member: {entry.filename}")
            names.add(normalized)

        entry = zipped.getinfo(member)
        if entry.file_size > 512 * 1024 * 1024: raise ValueError("Extracted executable exceeds size limit")
        with zipped.open(entry) as source, destination.open("xb") as output: shutil.copyfileobj(source, output)


def managed_environment(root):
    env = {k: v for k, v in os.environ.items() if not k.startswith("UV_") and k != "VIRTUAL_ENV"}
    env.update(UV_PYTHON_INSTALL_DIR=str(root / "python"), UV_CACHE_DIR=str(root / "cache"))
    return env


def checked(arguments, *, env=None):
    result = subprocess.run([str(arg) for arg in arguments], env=env, check=False)
    if result.returncode: raise RuntimeError(f"Step failed ({result.returncode}): {arguments[0]}")


def copy_application(source, app):
    """Copy runtime files and named documentation, never arbitrary checkout contents."""
    app.mkdir()
    for name in (
            "songdl.py",
            "pyproject.toml",
            "uv.lock",
            ".python-version",
            "README.md",
            "AGENTS.md",
            "CHANGELOG.md",
            "songdl.example.json"
    ):
        shutil.copy2(source / name, app / name)
    for directory, patterns in (
            (
                "songdownloader",
                (
                    "*.py",
                )
            ),
            (
                "scripts",
                (
                    "install-sd.ps1",
                    "uninstall-sd.ps1",
                    "build-launcher.ps1"
                )
            ),
            (
                "docs",
                (
                    "USAGE.md",
                    "BUILDING.md",
                    "DEVELOPMENT.md",
                    "TROUBLESHOOTING.md",
                    "cli-reference.md",
                    "cli-examples.md"
                )
            ),
            (
                "install",
                (
                    "manifest.json",
                    "launcher.cs",
                    "NOTICE.md"
                )
            )
    ):
        for pattern in patterns:
            for path in (source / directory).glob(pattern):
                destination = app / path.relative_to(source)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)


def registry_path():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            return winreg.QueryValueEx(key, "Path")
    except FileNotFoundError:
        return "", winreg.REG_EXPAND_SZ


def set_registry_path(value, kind):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        winreg.SetValueEx(key, "Path", 0, kind, value)


def path_entries(value):
    return [
        os.path.normcase(os.path.expandvars(entry.strip().strip('"'))).rstrip("\\/")
        for entry in value.split(";") if entry.strip()
    ]


def activate(root, slot, verify=None):
    """Publish only a verified slot; restore the prior pointer if PATH fails."""
    active = within(root / "active.txt", root)
    old = active.read_bytes() if active.exists() else None
    value, kind = registry_path()
    bin_path = str(root / "bin")
    added = os.path.normcase(bin_path).rstrip("\\/") not in path_entries(value)
    registration = within(root / "registration.json", root)
    prior_registration = read_json(registration) if registration.exists() else {}
    pending = root / (uuid.uuid4().hex + ".active")
    pending.write_text(str(slot), encoding="utf-8")
    path_changed = False

    try:
        pending.replace(active)
        if verify is not None:
            verify()
        if registry_path() != (value, kind):
            raise ValueError("User PATH changed during startup. Review again.")
        if added:
            set_registry_path(value + (";" if value else "") + bin_path, kind)
            path_changed = True
        write_json(registration, {"path_added": added or prior_registration.get("path_added", False)})
    except BaseException:
        if old is None: active.unlink(missing_ok=True)
        else:
            pending.write_bytes(old)
            pending.replace(active)
        if path_changed: set_registry_path(value, kind)
        raise


def _provision_tools(manifest, tools, cache):
    """Provision and check pinned media tools before activating a version."""
    for name in ("yt-dlp", "deno", "ffmpeg"):
        record = manifest["tools"][name]
        print(f"Provisioning {name} {record['version']}", flush=True)
        archive = verified_download(record, cache)
        destination = tools / (name + ".exe")
        if record.get("member"): extract_tool(archive, record["member"], destination)
        else: shutil.copyfile(archive, destination)
        if name == "ffmpeg":
            extract_tool(archive, record["member"].replace("ffmpeg.exe", "ffprobe.exe"), tools / "ffprobe.exe")
        result = subprocess.run(
            [
                str(destination),
                "-version" if name == "ffmpeg" else "--version"
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=30
        )
        if record["version"] not in result.stdout.splitlines()[0]:
            raise ValueError(f"Unexpected {name} executable version: {result.stdout[:200]}")


def _verify_runtime(app, tools, env):
    """Synchronize the private environment and verify synthetic MP3 support."""
    uv = tools / "uv.exe"
    pin = (app / ".python-version").read_text().strip()
    checked(
        [
            uv,
            "sync",
            "--locked",
            "--no-config",
            "--project",
            app,
            "--python",
            pin,
            "--managed-python"
        ],
        env=env
    )
    python = app / ".venv/Scripts/python.exe"
    checked([python, "-c", "import shazamio, mutagen, aiohttp_retry"], env=env)
    # Synthetic encoder check only; this makes no recognition request.
    with tempfile.TemporaryDirectory(prefix="songdl-install-") as temporary:
        audio = Path(temporary) / "tone.mp3"
        checked(
            [
                tools / "ffmpeg.exe",
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1",
                "-c:a",
                "libmp3lame",
                "-q:a",
                "0",
                audio
            ]
        )
        checked([python, "-c", "import sys; from mutagen.mp3 import MP3; assert MP3(sys.argv[1]).info.length > 0", audio])


def _prepare_launcher(root, slot, app):
    """Build a version launcher and validate or create the stable owned launcher."""
    launcher = slot / "sd.exe"
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    checked(
        [
            powershell,
            "-NoProfile",
            "-File",
            app / "scripts/build-launcher.ps1",
            "-Source",
            app / "install/launcher.cs",
            "-Destination",
            launcher
        ]
    )
    bin_dir = root / "bin"
    within(bin_dir, root)
    bin_dir.mkdir(exist_ok=True)
    target = within(bin_dir / "sd.exe", root)
    launcher_hash = within(root / "launcher.sha256", root)
    # Stable launcher is deliberately unchanged across updates. Never replace a foreign binary.
    if target.exists():
        with target.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if not launcher_hash.exists() or launcher_hash.read_text(encoding="ascii").strip() != actual:
            raise ValueError(f"Unowned launcher exists: {target}")
    else:
        with launcher.open("rb") as source_file, target.open("xb") as destination:
            shutil.copyfileobj(source_file, destination)
        with target.open("rb") as stream:
            launcher_hash.write_text(hashlib.file_digest(stream, "sha256").hexdigest(), encoding="ascii")
    return target


def install(root, slot, source, config):
    root, slot, source, config = (Path(os.path.abspath(path)) for path in (root, slot, source, config))
    within(root / "owner.json", root.parent)
    within(slot, root / "versions")

    if read_json(root / "owner.json") != OWNER:
        raise ValueError("Installation ownership marker mismatch")
    if (root / "bin/bundle.json").exists():
        raise ValueError("Use the standalone Setup executable to update or uninstall first.")
    if not slot.is_dir() or (slot / "app").exists():
        raise ValueError("Setup requires a new version directory")

    app = slot / "app"
    copy_application(source, app)
    manifest = read_json(app / "install/manifest.json")
    env = managed_environment(root)
    tools = slot / "tools"
    uv = tools / "uv.exe"
    checked([uv, "--version"], env=env)
    within(root / "cache/downloads", root)
    _provision_tools(manifest, tools, root / "cache/downloads")
    _verify_runtime(app, tools, env)
    config.mkdir(parents=True, exist_ok=True)
    write_json(
        app / "installation.json",
        {
            "config": str(config / "songdl.local.json"),
            "logs": str(root / "logs"),
            "tools": {n: str(tools / (n + ".exe")) for n in ("yt-dlp", "ffmpeg", "deno")}
        }
    )
    target = _prepare_launcher(root, slot, app)
    files = {p.relative_to(slot).as_posix(): digest(within(p, slot))
             for p in slot.rglob("*") if p.is_file()}
    write_json(slot / "owned.json", [*files, "checksums.json"])
    files["owned.json"] = digest(slot / "owned.json")
    write_json(slot / "checksums.json", {"owner": OWNER, "files": files})
    activate(root, slot, verify=lambda: checked([target, "--version"]))
    print(f"Installed locally. Restart your terminal/host for USER PATH. Run immediately: {target}")
    print(f"Settings: {config / 'songdl.local.json'}; diagnostics: {root / 'logs'}")
    import_source = source / "songdl.local.json"
    if import_source.is_file():
        quoted = "'" + str(import_source).replace("'", "''") + "'"
        print(f"Existing checkout settings detected; optionally review/import after setup: sd config import {quoted}")
        print("Import requires its own preview/consent; the source is preserved. No settings were imported by setup.")
    print("Online recognition and fresh Windows x64 acceptance are separate; no online test was run.")


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        if len(sys.argv) != 6 or sys.argv[1] != "install":
            raise ValueError("Use scripts/install-sd.ps1 to preview and approve setup.")
        install(*sys.argv[2:])
    except (Exception, KeyboardInterrupt) as exc:
        print(f"Setup failed: {exc}. Sources and prior installation are retained; inspect the incomplete version directory.", file=sys.stderr)
        sys.exit(130 if isinstance(exc, KeyboardInterrupt) else 1)
