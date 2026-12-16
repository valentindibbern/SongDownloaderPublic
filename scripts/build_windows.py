"""Build one committed snapshot in a disposable Windows workspace."""
from importlib.metadata import version
import hashlib
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile

from songdownloader import __version__
from songdownloader.maintenance import inventory
from songdownloader.setup_windows import OWNER, _provision_tools, digest, extract_tool, read_json, verified_download, write_json
from scripts.verify_dist import require, verify
from tests.installer_console import check_setup_console


ROOT = Path.cwd()
OUTPUT = ROOT / "out"


def package(name):
    subprocess.run([sys.executable, "-m", "PyInstaller", "--log-level", "WARN",
                    "--distpath", OUTPUT, ROOT / f"packaging/{name}.spec"], check=True)


def notices(folder, cache, manifest):
    licenses = folder / "notices"
    licenses.mkdir()
    shutil.copyfile(ROOT / "install/manifest.json", licenses / "manifest.json")
    for name, record in read_json("packaging/notices.json").items():
        shutil.copyfile(verified_download(record, cache), licenses / name)
    python = Path(sys.base_prefix)
    license_file = next(p for p in (python / "LICENSE.txt", python / "LICENSE", python / "Lib/LICENSE.txt") if p.exists())
    shutil.copyfile(license_file, licenses / "Python.txt")
    ff = manifest["tools"]["ffmpeg"]
    archive = cache / ff["sha256"]
    for name in ("LICENSE", "README.txt"):
        extract_tool(archive, ff["member"].split("/")[0] + "/" + name, licenses / ("FFmpeg-" + name))
    install = folder / "install"
    install.mkdir()
    shutil.copyfile(ROOT / "install/NOTICE.md", install / "NOTICE.md")
    for name in ("AGENTS.md", "CHANGELOG.md", "README.md"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, folder / name)
    for file in ("USAGE.md", "TROUBLESHOOTING.md", "cli-reference.md", "cli-examples.md",
                 "DEVELOPMENT.md", "BUILDING.md"):
        target = folder / "docs" / file
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / "docs" / file, target)


def build(sha, destination, cache):
    # Hosted Windows can supply an 8.3 short name for TEMP. Keep the same
    # canonical spelling in the test process, its fixtures and all children.
    temp = str(Path(tempfile.gettempdir()).resolve(strict=True))
    tempfile.tempdir = temp
    os.environ.update(TEMP=temp, TMP=temp)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    manifest = read_json("install/manifest.json")
    target = manifest["platform"]
    require(target == "windows-x86_64" and sys.platform == "win32" and platform.machine() == "AMD64"
            and struct.calcsize("P") == 8, "Windows x64 required")
    require(platform.python_version() == Path(".python-version").read_text().strip(), "Wrong Python")
    require(project["version"] == __version__, "Version disagreement")
    name = f"SongDownloader-{__version__}-unreleased-{sha[:12]}-{target}"
    tools = ROOT / "tools"
    tools.mkdir()
    _provision_tools(manifest, tools, cache)
    os.environ["PATH"] = str(tools) + os.pathsep + os.environ["PATH"]
    suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    require(result.testsRun > 0 and result.wasSuccessful() and not result.skipped, "Missing, failed or skipped tests")

    package("songdownloader")
    folder = OUTPUT / "SongDownloader"
    shutil.copytree(tools, folder / "_internal/tools")
    notices(folder, cache, manifest)
    verify(folder / "sd.exe")
    files = inventory(folder)
    write_json(OUTPUT / "inventory.json", dict(owner=OWNER, source=sha, version=__version__, target=target, files=files))
    os.environ["SD_VERIFIED_FOLDER"] = str(folder)
    package("setup")
    setup = OUTPUT / "Setup.exe"
    verify(setup)
    check_setup_console(setup)
    require(inventory(folder) == files, "Folder changed during packaging")
    accepted = OUTPUT / "checked"
    accepted.mkdir()
    archive = accepted / f"{name}.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as output:
        for relative in files:
            output.write(folder / relative, f"SongDownloader/{relative}")
    with zipfile.ZipFile(archive) as output:
        for relative, checksum in files.items():
            with output.open(f"SongDownloader/{relative}") as stream:
                require(hashlib.file_digest(stream, "sha256").hexdigest() == checksum,
                        f"ZIP contents changed: {relative}")
    setup.rename(accepted / f"{name}-Setup.exe")
    metadata = dict(source=sha, version=__version__, target=target, python=platform.python_version(),
                    pyinstaller=version("pyinstaller"), signing="unsigned", tests=result.testsRun,
                    inputs={key: digest(Path(key)) for key in ("uv.lock", "install/manifest.json", "packaging/notices.json", "pyproject.toml")},
                    tools={key: value["version"] for key, value in manifest["tools"].items()})
    metadata["tools"].update(ejs=manifest["tools"]["yt-dlp"]["ejs"], ffprobe=manifest["tools"]["ffmpeg"]["version"])
    write_json(accepted / "build.json", metadata)
    checksums = "".join(f"{digest(path)}  {path.name}\n" for path in sorted(accepted.iterdir()))
    (accepted / "SHA256SUMS.txt").write_text(checksums, encoding="ascii")
    destination.mkdir(exist_ok=True)
    result_dir = destination / name
    accepted.rename(result_dir)
    print(f"Verified development outputs: {result_dir}")


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
