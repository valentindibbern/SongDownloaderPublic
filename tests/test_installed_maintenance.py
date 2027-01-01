"""Offline release fixtures and actual isolated uninstall file operations."""
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from io import StringIO
import ntpath
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from songdownloader.arguments import parse_invocation
from songdownloader.full_uninstall import uninstall_all
from songdownloader.installed_maintenance import Installed, update
from songdownloader.public_update import (REPOSITORY, download, extract_source, release_asset,
                                          select_release)
from songdownloader.setup_windows import OWNER, PRIVATE, digest, record_private_files, write_json


def release(version, **options):
    return {"tag_name": f"v{version}", "draft": False, "prerelease": False, "assets": [], **options}


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.work / "Local" / "SongDownloader"
        self.config = self.work / "Roaming" / "SongDownloader"
        self.output = self.enterContext(redirect_stdout(StringIO()))

    def file(self, path, data=b"fixture"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_version_alias_and_exclusive_maintenance_actions(self):
        outputs = []
        for flag in ("-v", "--version"):
            with redirect_stdout(StringIO()) as output, self.assertRaises(SystemExit) as exit_status:
                parse_invocation([flag])
            self.assertEqual(exit_status.exception.code, 0)
            outputs.append(output.getvalue())
        self.assertEqual(*outputs)
        self.assertEqual(parse_invocation(["--update"]).mode, "update")
        self.assertEqual(parse_invocation(["--uninstall"]).mode, "uninstall")
        for arguments in (["--update", "--uninstall"], ["--uninstall", "URL"],
                          ["--config", "file.json", "--update"], ["-v", "--update"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exit_status:
                parse_invocation(arguments)
            self.assertEqual(exit_status.exception.code, 2)

    def test_public_update_selection_integrity_and_source_archive(self):
        package = self.work / "source.zip"
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("project/pyproject.toml", '[project]\nversion = "1.10.0"')
            for name in ("install/manifest.json", "scripts/install-sd.ps1", "uv.lock", ".python-version"):
                archive.writestr(f"project/{name}", "fixture")
        selected = select_release([release("1.9.0"), release("1.10.0"), release("2.0.0", prerelease=True)])
        name = "SongDownloader-1.10.0-source.zip"
        selected["assets"] = [{"name": name, "state": "uploaded", "size": package.stat().st_size,
                               "digest": f"sha256:{digest(package)}",
                               "browser_download_url": f"https://github.com/{REPOSITORY}/releases/download/v1.10.0/{name}"}]
        asset = release_asset(selected, "source")
        with self.assertRaisesRegex(ValueError, "missing the package"):
            release_asset(selected, "standalone")
        with self.assertRaisesRegex(ValueError, "No stable release"):
            select_release([])
        staged = self.work / "staged.zip"
        download(asset, staged, package)
        self.assertEqual(extract_source(staged, self.work / "expanded", asset.version), self.work / "expanded/project")
        self.file(package, b"x" * asset.size)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            download(asset, self.work / "corrupt.zip", package)
        with zipfile.ZipFile(staged, "a") as archive:
            archive.writestr("project/../escape", "fixture")
        with self.assertRaisesRegex(ValueError, "Unsafe source archive"):
            extract_source(staged, self.work / "unsafe", asset.version)
        self.assertFalse((self.work / "unsafe").exists())

    def test_source_archive_checks_windows_names_without_ntpath_isreserved(self):
        package = self.work / "release.zip"
        stage = self.work / "expanded"
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("pyproject.toml", '[project]\nversion = "1.10.0"')
            for name in ("install/manifest.json", "scripts/install-sd.ps1", "uv.lock", ".python-version"):
                archive.writestr(name, "fixture")
        # Exercise the Windows path checks used by Python 3.11 and 3.12.
        with patch.dict(ntpath.__dict__):
            ntpath.__dict__.pop("isreserved", None)
            self.assertEqual(extract_source(package, stage, "1.10.0"), stage)
            with zipfile.ZipFile(package, "a") as archive:
                archive.writestr("AUX.txt", "fixture")
            unsafe = self.work / "unsafe"
            with self.assertRaisesRegex(ValueError, "Unsafe source archive"):
                extract_source(package, unsafe, "1.10.0")
            self.assertFalse(unsafe.exists())

    def test_full_uninstall_removes_owned_source_files_and_keeps_unrelated_data(self):
        launcher = self.file(self.root / "bin/sd.exe")
        write_json(self.root / "owner.json", OWNER)
        write_json(self.root / "registration.json", {"path_added": True})
        (self.root / "launcher.sha256").write_text(digest(launcher), encoding="ascii")
        slot = self.root / "versions" / ("a" * 32)
        app = self.file(slot / "app/songdl.py")
        write_json(slot / "owned.json", ["app/songdl.py", "checksums.json"])
        write_json(slot / "checksums.json", {"owner": OWNER, "files": {
            "app/songdl.py": digest(app), "owned.json": digest(slot / "owned.json")}})
        (self.root / "active.txt").write_text(str(slot), encoding="utf-8")
        settings = self.file(self.config / "songdl.local.json")
        logs = self.file(self.root / "logs/2026-12-31_12-30-00-000000_1234abcd/app.log")
        owned_cache = self.file(self.root / "cache/downloads/artifact")
        unrelated = self.file(self.root / "cache/my-audio.mp3")
        baseline = self.work / "baseline.json"
        write_json(baseline, ["cache/my-audio.mp3"])
        record_private_files(self.root, baseline)
        self.assertNotIn("my-audio", (self.root / PRIVATE).read_text())
        path = (f"other;{launcher.parent}", 2)
        with (patch("songdownloader.full_uninstall.maintenance_lock", side_effect=nullcontext),
              patch("songdownloader.full_uninstall.idle"),
              patch("songdownloader.full_uninstall.registry_path", return_value=path),
              patch("songdownloader.full_uninstall.set_registry_path") as set_path,
              patch("songdownloader.full_uninstall.approve", side_effect=[False, True])):
            self.assertEqual(uninstall_all(self.root, self.config), 1)
            self.assertTrue(launcher.exists())
            set_path.assert_not_called()
            self.assertEqual(uninstall_all(self.root, self.config), 0)
            set_path.assert_called_once_with("other", 2)
        for removed in (launcher, slot, logs, settings, owned_cache, self.config):
            self.assertFalse(removed.exists(), removed)
        self.assertEqual(unrelated.read_bytes(), b"fixture")

    def test_update_passes_verified_package_and_expected_identity_to_setup(self):
        source = self.file(self.work / "checked.exe", b"verified local release")
        stage = self.work / "maintenance"
        stage.mkdir()
        name = "SongDownloader-1.10.0-windows-x86_64-Setup.exe"
        selected = release("1.10.0", assets=[{
            "name": name, "state": "uploaded", "size": source.stat().st_size, "digest": f"sha256:{digest(source)}",
            "browser_download_url": f"https://github.com/{REPOSITORY}/releases/download/v1.10.0/{name}",
        }])
        asset = release_asset(selected, "standalone")
        current = Installed("standalone", "1.9.0", "old-receipt")

        def install(command, **kwargs):
            self.assertEqual(command[0].read_bytes(), source.read_bytes())
            self.assertEqual(command[1:], ["--expected-version", "1.10.0", "--expected-active-digest", "old-receipt"])
            return subprocess.CompletedProcess(command, 0)

        with (patch("songdownloader.installed_maintenance.identify", return_value=current),
              patch("songdownloader.installed_maintenance.subprocess.run", side_effect=install),
              patch("songdownloader.installed_maintenance.checked", return_value="SongDownloader 1.10.0")):
            self.assertEqual(update(self.root, stage, current, asset, source), 0)

    def test_recheck_rejects_changed_proposal_before_path_or_payload_writes(self):
        launcher = self.file(self.root / "bin/sd.exe")
        write_json(self.root / "owner.json", OWNER)
        write_json(self.root / "bin/bundle.json", {"owner": OWNER, "path_added": True,
                                                   "files": {"sd.exe": digest(launcher)}})
        settings = self.file(self.config / "songdl.local.json")

        def approve_change():
            settings.write_bytes(b"changed during review")
            return True

        with (patch("songdownloader.full_uninstall.maintenance_lock", side_effect=nullcontext),
              patch("songdownloader.full_uninstall.idle"),
              patch("songdownloader.full_uninstall.registry_path", return_value=(str(launcher.parent), 2)),
              patch("songdownloader.full_uninstall.set_registry_path") as set_path,
              patch("songdownloader.full_uninstall.approve", side_effect=approve_change),
              self.assertRaisesRegex(ValueError, "proposal changed")):
            uninstall_all(self.root, self.config)
        set_path.assert_not_called()
        self.assertTrue(launcher.exists())
        self.assertEqual(settings.read_bytes(), b"changed during review")

    def test_standalone_removal_cleans_verified_stages_and_preserves_external_files(self):
        launcher = self.file(self.root / "bin/sd.exe")
        stage = self.file(self.root / ("stage-" + "a" * 32) / "sd.exe")
        write_json(self.root / "owner.json", OWNER)
        for executable in (launcher, stage):
            write_json(executable.parent / "bundle.json", {"owner": OWNER, "path_added": False,
                                                          "files": {"sd.exe": digest(executable)}})
        settings = self.file(self.config / "songdl.local.json")
        unrelated = self.file(self.config / "unrelated.mp3")
        with (patch("songdownloader.full_uninstall.maintenance_lock", side_effect=nullcontext),
              patch("songdownloader.full_uninstall.idle"),
              patch("songdownloader.full_uninstall.registry_path", return_value=("", 2)),
              patch("songdownloader.full_uninstall.approve", return_value=True)):
            self.assertEqual(uninstall_all(self.root, self.config), 0)
        self.assertFalse(self.root.exists())
        self.assertFalse(settings.exists())
        self.assertEqual(unrelated.read_bytes(), b"fixture")
