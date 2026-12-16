"""Windows setup behaviour with real files and an isolated user PATH boundary."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from songdownloader import __version__, frozen_setup as setup, installation, maintenance
from songdownloader.frozen_setup import approve
from songdownloader.setup_windows import OWNER, digest, verified_download, write_json


class StandaloneTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name).resolve()
        self.root = self.work / "Local 音楽" / "SongDownloader"
        self.root.parent.mkdir()
        self.payload = self.work / "payload"
        self.payload.mkdir()
        (self.payload / "sd.exe").write_bytes(b"fixture")
        (self.payload / "_internal").mkdir()
        (self.payload / "_internal/core").write_bytes(b"fixture runtime")
        self.settings = self.work / "settings/SongDownloader/songdl.local.json"
        self.settings.parent.mkdir(parents=True)
        self.settings.write_bytes(b"private")
        self.path = "unrelated"
        self.record = dict(owner=OWNER, version=__version__, source="a"*40, target="windows-x86_64",
                           files=maintenance.inventory(self.payload))
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch.dict(os.environ, APPDATA=str(self.settings.parent.parent),
                                     LOCALAPPDATA=str(self.root.parent), PATH="", PATHEXT=".EXE;.CMD"))
        self.enterContext(patch.object(setup, "registry_path", self.get_path))
        self.enterContext(patch.object(setup, "set_registry_path", self.set_path))
        self.enterContext(patch.object(setup, "approve", return_value=True))
        self.enterContext(patch.object(maintenance, "idle"))
        self.idle = self.enterContext(patch.object(setup, "idle"))
        self.verify = self.enterContext(patch.object(setup, "verify"))
        self.launch = self.enterContext(patch.object(setup.subprocess, "run"))

    def get_path(self):
        return self.path, 2

    def set_path(self, value, kind):
        self.assertEqual(kind, 2)
        self.path = value

    def install(self, consent=lambda: True):
        return setup.install(self.root, self.payload, self.record, get_path=self.get_path,
                             set_path=self.set_path, consent=consent)

    def test_frozen_paths_are_independent_of_checkout_extraction_and_cwd(self):
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "_MEIPASS", self.payload, create=True):
            self.assertEqual(installation.configuration_path(), self.settings)
            self.assertEqual(installation.diagnostic_root(), self.root / "logs")
            self.assertEqual(Path(installation.installation()["tools"]["deno"]), self.payload / "tools/deno.exe")

    def test_empty_rejected_invalid_and_cancelled_proposals_create_nothing(self):
        # Exercise the real consent function separately from test approvals.
        with patch.object(setup, "interactive_terminal", return_value=True):
            for value in ("", "no", "maybe", EOFError()):
                with patch("builtins.input", side_effect=[value]):
                    self.assertEqual(self.install(approve), 1)
            with patch("builtins.input", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                self.install(approve)
        self.assertFalse(self.root.exists())

    def test_install_update_uninstall_retains_user_files_and_only_owned_path_removed(self):
        self.assertEqual(self.install(), 0)
        self.assertEqual(self.install(), 0)
        self.assertFalse((self.root / "retired").exists())
        self.record["source"] = "b"*40
        self.assertEqual(self.install(), 0)
        self.assertEqual(self.path, "unrelated;" + str(self.root / "bin"))
        self.assertEqual(len(list((self.root / "retired").iterdir())), 1)
        note = self.root / "bin/note.txt"
        note.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "unknown"):
            self.install()
        for _ in range(2):
            self.assertEqual(setup.uninstall(self.root), 0)
        self.assertEqual(self.path, "unrelated")
        self.assertEqual(note.read_bytes(), b"keep")
        self.assertEqual(self.settings.read_bytes(), b"private")
        self.assertFalse((self.root / "bin/sd.exe").exists())

    def test_preexisting_path_is_not_removed_on_uninstall(self):
        self.path = "unrelated;" + str(self.root / "bin")
        self.install()
        setup.uninstall(self.root)
        self.assertEqual(self.path, "unrelated;" + str(self.root / "bin"))

    @unittest.skipUnless(os.name == "nt", "Native Windows setup coordination")
    def test_maintenance_blocks_both_source_scripts_until_closed(self):
        repo = Path(__file__).resolve().parents[1]
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        with setup.maintenance_lock():
            with self.assertRaisesRegex(OSError, "in progress"):
                with setup.maintenance_lock():
                    self.fail("Concurrent setup was admitted")
            for script in ("install-sd.ps1", "uninstall-sd.ps1"):
                with subprocess.Popen([shell, "-NoProfile", "-File", repo / "scripts" / script],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
                    _, error = child.communicate(timeout=30)
                    self.assertEqual(child.returncode, 1)
                    self.assertIn(b"maintenance operation", b" ".join(error.split()))
        with setup.maintenance_lock():
            self.assertFalse(self.root.exists())

    def test_update_downgrade_and_late_stage_change_leave_prior_installation(self):
        self.install()
        installed = self.root / "bin" / setup.RECEIPT
        original = installed.read_bytes()
        write_json(installed, dict(self.record, path_added=True, version="999.0.0"))
        with self.assertRaisesRegex(ValueError, "Downgrade"):
            self.install()
        installed.write_bytes(original)
        self.record["source"] = "c"*40
        self.idle.side_effect = lambda root: next(root.glob("stage-*/sd.exe")).write_bytes(b"foreign")
        with self.assertRaisesRegex(ValueError, "Changed"):
            self.install()
        self.assertEqual(installed.read_bytes(), original)
        self.assertEqual((installed.parent / "sd.exe").read_bytes(), b"fixture")

    def test_path_edit_during_switch_is_not_overwritten(self):
        self.path = "unrelated;"
        def edit_path(*args, **kwargs):
            self.path += "another"
        self.launch.side_effect = edit_path
        with self.assertRaisesRegex(ValueError, "PATH changed"):
            self.install()
        self.assertEqual(self.path, "unrelated;another")
        self.assertFalse((self.root / "bin").exists())
        self.launch.side_effect = None
        self.path = "unrelated;"
        self.install()
        setup.uninstall(self.root)
        self.assertEqual(self.path, "unrelated;")

    def test_partial_uninstall_retries_without_touching_new_files(self):
        self.install()
        def interrupt(items):
            maintenance.remove_files(items[:1])
            raise KeyboardInterrupt()
        with patch.object(setup, "remove_files", side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            setup.uninstall(self.root)
        self.assertTrue((self.root / "bin" / setup.RECEIPT).exists())
        extra = self.root / "bin" / "unrelated.txt"
        extra.write_text("keep")
        self.assertEqual(setup.uninstall(self.root), 0)
        self.assertEqual(extra.read_text(), "keep")
        self.assertEqual(self.path, "unrelated")

    def test_refuse_wrong_hash_version_architecture_low_space_and_command_conflict(self):
        for field in ("target", "version", "files"):
            with self.subTest(field=field), patch.dict(self.record, {field: "invalid"}), self.assertRaises(ValueError):
                self.install()
        with patch("shutil.disk_usage", return_value=type("Disk", (), {"free": 0})), self.assertRaises(OSError):
            self.install()
        (self.work / "sd.cmd").write_text("foreign")
        with patch.dict(os.environ, PATH=str(self.work)), self.assertRaisesRegex(ValueError, "Another sd"):
            self.install()
        self.assertFalse(self.root.exists())

    def test_source_installation_is_never_overwritten(self):
        self.root.mkdir()
        write_json(self.root / "owner.json", OWNER)
        (self.root / "active.txt").write_text("existing")
        with self.assertRaisesRegex(ValueError, "Source installation"):
            self.install()
        self.assertEqual((self.root / "active.txt").read_text(), "existing")

    def test_failed_update_and_running_process_keep_active_version_then_retry(self):
        self.install()
        before = maintenance.inventory(self.root / "bin")
        self.record["source"] = "b"*40
        for boundary, failure in ((self.verify, KeyboardInterrupt()), (self.idle, OSError("busy")),
                                  (self.launch, OSError("startup"))):
            boundary.side_effect = failure
            with self.assertRaises(type(failure)):
                self.install()
            boundary.side_effect = None
            self.assertEqual(maintenance.inventory(self.root / "bin"), before)
        self.assertEqual(self.install(), 0)
        self.assertNotEqual(maintenance.inventory(self.root / "bin"), before)

    def test_registry_failure_rolls_back_then_retry_succeeds(self):
        with patch.object(self, "set_path", side_effect=OSError("registry denied")), self.assertRaises(OSError):
            self.install()
        self.assertFalse((self.root / "bin").exists())
        self.assertEqual(self.install(), 0)

    def test_changed_launcher_or_path_after_preview_blocks_removal(self):
        self.install()
        target = self.root / "bin/sd.exe"
        def replace():
            target.write_bytes(b"unrelated")
            return True
        with patch.object(setup, "approve", side_effect=replace), self.assertRaises(ValueError):
            setup.uninstall(self.root)
        self.assertEqual(target.read_bytes(), b"unrelated")
        self.assertIn(str(self.root / "bin"), self.path)

    def test_network_failure_does_not_publish_a_cached_download(self):
        with patch("urllib.request.urlopen", side_effect=TimeoutError("offline")), self.assertRaises(TimeoutError):
            verified_download({"sha256": "0"*64, "url": "https://example.invalid"}, self.work)
        self.assertFalse((self.work / ("0"*64)).exists())

    def test_cleanup_limits_slots_cache_and_rechecks_after_approval(self):
        self.install()
        self.record["source"] = "b"*40
        self.install()
        active = self.root / "bin/sd.exe"
        old = next((self.root / "retired").iterdir())
        unknown = old / "user.mp3"
        unknown.write_bytes(b"music")
        cache = self.root / "cache/downloads"
        cache.mkdir(parents=True)
        (cache / "temporary.part").write_bytes(b"incomplete")
        key = digest(active)
        shutil.copyfile(active, cache / key)
        (cache / ("0"*64)).write_bytes(b"bad")
        manifest = {"tools": {"ok": {"sha256": key}, "bad": {"sha256": "0"*64}}}
        self.assertEqual(maintenance.cleanup(self.root, manifest, lambda: False), 1)
        self.assertTrue((cache / key).exists())
        def change():
            (old / "sd.exe").write_bytes(b"changed")
            return True
        with self.assertRaisesRegex(ValueError, "changed"):
            maintenance.cleanup(self.root, manifest, change)
        self.assertTrue((cache / key).exists())
        shutil.copyfile(active, old / "sd.exe")
        self.assertEqual(maintenance.cleanup(self.root, manifest, lambda: True), 0)
        self.assertFalse((old / "sd.exe").exists())
        self.assertFalse((cache / key).exists())
        self.assertTrue((cache / "temporary.part").exists())
        self.assertTrue((cache / ("0"*64)).exists())
        self.assertEqual(unknown.read_bytes(), b"music")
        self.assertEqual(active.read_bytes(), b"fixture")

    def test_source_slots_require_hashes_and_never_include_active_or_escaping_files(self):
        self.root.mkdir()
        write_json(self.root / "owner.json", OWNER)
        slots = [self.root / "versions" / (char*32) for char in "abcd"]
        for slot in slots:
            slot.mkdir(parents=True)
            (slot / "app").write_bytes(b"app")
            if slot != slots[2]:
                name = "../escape" if slot == slots[3] else "app"
                write_json(slot / "checksums.json", {"owner": OWNER, "files": {name: digest(slot / "app")}})
        (self.root / "active.txt").write_text(str(slots[0]), encoding="utf-8")
        maintenance.cleanup(self.root, {"tools": {}}, lambda: True)
        self.assertEqual([(slot / "app").exists() for slot in slots], [True, False, True, True])
