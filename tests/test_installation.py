"""Installer trust boundaries, rollback and installed runtime paths."""
import hashlib
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from songdownloader import installation, setup_windows as setup
from songdownloader.config import load_settings
from songdownloader.diagnostics import Diagnostics


class InstallationTests(unittest.TestCase):
    def test_setup_child_reports_a_sanitized_failure_and_suppresses_success_output(self):
        with redirect_stdout(io.StringIO()) as output:
            setup.checked([sys.executable, "-c", "print('routine package inventory')"])
        self.assertEqual(output.getvalue(), "")
        with self.assertRaises(RuntimeError) as failure:
            setup.checked([sys.executable, "-c",
                           "import sys; print('Read timed out at https://example.test/signed?token=private', "
                           "file=sys.stderr); sys.exit(7)"])
        message = str(failure.exception)
        self.assertIn("code 7", message)
        self.assertIn("Read timed out", message)
        self.assertNotIn("https://", message)
        self.assertNotIn("private", message)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def test_installed_config_overrides_managed_tools_and_uses_durable_paths(self):
        project = self.root / "app"
        project.mkdir()
        config = self.root / "settings/songdl.local.json"
        config.parent.mkdir()
        config.write_text(json.dumps({"output": "Music", "tools": {"ffmpeg": "chosen"}}))
        setup.write_json(project / "installation.json", {"config": str(config),
                         "logs": str(self.root / "diagnostics"), "tools": {"ffmpeg": "managed", "deno": "managed-deno"}})
        with patch.object(installation, "PROJECT", project):
            settings = load_settings()
            self.assertEqual(settings["output"], config.parent / "Music")
            self.assertEqual(settings["tools"], {"ffmpeg": "chosen", "deno": "managed-deno"})
            config.write_text('{"output":"Music","tools":{"ffmpeg":""}}')
            self.assertEqual(load_settings()["tools"]["ffmpeg"], "managed")
            config.write_text('{"output":"Music","tools":{"ffmpeg":null}}')
            with self.assertRaises(ValueError):
                load_settings()
            diag = Diagnostics()
            self.assertEqual(diag.folder.parent, self.root / "diagnostics")
            diag.finish("test", 0)
        self.assertFalse((project / "logs").exists())

    def test_explicit_development_config_does_not_inherit_installation(self):
        config = self.root / "songdl.local.json"
        config.write_text('{"output":"Music"}')
        with patch("songdownloader.config.installation", side_effect=AssertionError("installed settings queried")):
            self.assertEqual(load_settings(config)["tools"], {})

    def test_source_copy_excludes_settings_secrets_and_runtime_data_inside_code_directories(self):
        repository = Path(__file__).resolve().parents[1]
        source = self.root / "source"
        source.mkdir()
        for name in ("songdl.py", "pyproject.toml", "uv.lock", ".python-version", "README.md", "AGENTS.md", "CHANGELOG.md", "songdl.example.json"):
            shutil.copy2(repository / name, source / name)
        for directory in ("songdownloader", "scripts", "install", "docs"):
            shutil.copytree(repository / directory, source / directory)
            (source / directory / ".env").write_text("secret")
            (source / directory / "songdl.local.json").write_text("private settings")
        (source / "songdl.local.json").write_text("private settings")
        (source / "plans/done").mkdir(parents=True)
        (source / "plans/done/PLAN_GIT_WORKFLOW.md").write_text("private plan")
        app = self.root / "app"
        setup.copy_application(source, app)
        self.assertTrue((app / "songdownloader/cli.py").exists())
        for name in ("recognition.py", "metadata.py", "source_probe.py", "spotify.py", "configuration_import.py"):
            self.assertEqual((app / "songdownloader" / name).read_bytes(), (repository / "songdownloader" / name).read_bytes())
        self.assertFalse((app / "songdownloader/picard.py").exists())
        self.assertFalse((app / "songdownloader/picard_plugin").exists())
        self.assertTrue((app / "scripts/uninstall-sd.ps1").exists())
        self.assertTrue((app / "install/manifest.json").exists())
        for name in ("USAGE.md", "DEVELOPMENT.md", "TROUBLESHOOTING.md", "cli-reference.md", "cli-examples.md"):
            self.assertEqual((app / "docs" / name).read_bytes(), (repository / "docs" / name).read_bytes())
        for name in ("AGENTS.md", "CHANGELOG.md"):
            self.assertEqual((app / name).read_bytes(), (repository / name).read_bytes())
        self.assertFalse((app / "plans").exists())
        self.assertFalse(list(app.rglob(".env")))
        self.assertFalse(list(app.rglob("songdl.local.json")))
        self.assertFalse(list(app.rglob("*.pyc")))

    def test_artifact_hash_checked_before_use_and_cache_rechecked(self):
        content = b"verified fixture"
        record = {"url": "https://example.test/tool", "sha256": hashlib.sha256(content).hexdigest()}
        response = io.BytesIO(content)
        response.url = record["url"]
        with patch("urllib.request.urlopen", return_value=response) as fetch:
            artifact = setup.verified_download(record, self.root)
            self.assertEqual(artifact.read_bytes(), content)
            self.assertEqual(setup.verified_download(record, self.root), artifact)
            self.assertEqual(fetch.call_count, 1)
        artifact.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            setup.verified_download(record, self.root)

    def test_failed_download_never_becomes_verified_artifact(self):
        response = io.BytesIO(b"wrong")
        response.url = "https://example.test/tool"
        record = {"url": response.url, "sha256": "0" * 64}
        with patch("urllib.request.urlopen", return_value=response), self.assertRaisesRegex(ValueError, "checksum mismatch"):
            setup.verified_download(record, self.root)
        self.assertFalse((self.root / record["sha256"]).exists())
        self.assertEqual(len(list(self.root.glob("*.part"))), 1)

    def test_archive_traversal_links_duplicates_and_absolute_names_rejected(self):
        for bad in ("../escape", "C:/escape", "/escape", "..\\escape"):
            with self.subTest(bad=bad):
                archive = self.root / "archive.zip"
                with zipfile.ZipFile(archive, "w") as zipped:
                    zipped.writestr("tool.exe", b"ok")
                    zipped.writestr(bad, b"bad")
                with self.assertRaisesRegex(ValueError, "Unsafe archive"):
                    setup.extract_tool(archive, "tool.exe", self.root / "tool.exe")
                self.assertFalse((self.root / "tool.exe").exists())
        with zipfile.ZipFile(archive, "w") as zipped:
            entry = zipfile.ZipInfo("tool.exe")
            entry.external_attr = 0o120777 << 16
            zipped.writestr(entry, b"linked")
        with self.assertRaisesRegex(ValueError, "Unsafe archive"):
            setup.extract_tool(archive, "tool.exe", self.root / "tool.exe")
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr("tool.exe", b"one")
            zipped.writestr("TOOL.EXE", b"two")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            setup.extract_tool(archive, "tool.exe", self.root / "tool.exe")

    def test_extraction_copies_only_requested_binary_without_overwrite(self):
        archive = self.root / "archive.zip"
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr("bin/tool.exe", b"binary")
            zipped.writestr("other.txt", b"unneeded")
        destination = self.root / "tool.exe"
        setup.extract_tool(archive, "bin/tool.exe", destination)
        self.assertEqual(destination.read_bytes(), b"binary")
        self.assertFalse((self.root / "other.txt").exists())
        with self.assertRaises(FileExistsError):
            setup.extract_tool(archive, "bin/tool.exe", destination)

    def test_failed_activation_restores_previous_pointer_and_path(self):
        active = self.root / "active.txt"
        active.write_bytes(b"previous")
        def fail():
            raise RuntimeError("startup failed")
        with patch.object(setup, "registry_path", return_value=("existing", 2)), patch.object(setup, "set_registry_path"):
            with self.assertRaisesRegex(RuntimeError, "startup failed"):
                setup.activate(self.root, self.root / "versions/new", verify=fail)
        self.assertEqual(active.read_bytes(), b"previous")

    def test_path_failure_restores_prior_installation(self):
        active = self.root / "active.txt"
        active.write_text("old")
        with patch.object(setup, "registry_path", return_value=("old-path", 2)), patch.object(
                setup, "set_registry_path", side_effect=[OSError("denied"), None]):
            with self.assertRaisesRegex(OSError, "denied"):
                setup.activate(self.root, self.root / "versions/new")
        self.assertEqual(active.read_text(), "old")

    def test_repeated_activation_does_not_duplicate_path_and_retains_ownership(self):
        bin_path = str(self.root / "bin")
        setup.write_json(self.root / "registration.json", {"path_added": True})
        with patch.object(setup, "registry_path", return_value=(bin_path + ";other", 2)), patch.object(setup, "set_registry_path") as setter:
            setup.activate(self.root, self.root / "versions/new")
            setter.assert_not_called()
        self.assertTrue(setup.read_json(self.root / "registration.json")["path_added"])

    def test_inherited_uv_and_active_environment_cannot_redirect_setup(self):
        with patch.dict(os.environ, {"UV_PROJECT_ENVIRONMENT": "foreign", "UV_PYTHON": "foreign", "VIRTUAL_ENV": "foreign"}):
            env = setup.managed_environment(self.root)
        self.assertNotIn("VIRTUAL_ENV", env)
        self.assertNotIn("UV_PROJECT_ENVIRONMENT", env)
        self.assertNotIn("UV_PYTHON", env)
        self.assertEqual(env["UV_PYTHON_INSTALL_DIR"], str(self.root / "python"))

    def test_owned_paths_cannot_escape(self):
        for path in (self.root, self.root.parent / "unrelated", self.root / "../unrelated"):
            with self.assertRaises(ValueError):
                setup.within(path, self.root)

    @unittest.skipUnless(os.name == "nt", "Windows installer orchestration")
    def test_preparation_failures_never_activate_and_success_preserves_existing_settings(self):
        """Real staging files/archives and activation; external downloads/tools are controlled."""
        repository = Path(__file__).resolve().parents[1]
        source = self.root / "source's checkout"
        setup.copy_application(repository, source)
        source_config = source / "songdl.local.json"
        source_config.write_bytes(b"preserve private checkout settings; never parse during setup")
        root = self.root / "installation"
        root.mkdir()
        setup.write_json(root / "owner.json", setup.OWNER)
        (root / "active.txt").write_bytes(b"previous-version")
        config = self.root / "settings"
        config.mkdir()
        settings = config / "songdl.local.json"
        settings.write_bytes(b'{"output":"preserve"}')
        manifest = setup.read_json(repository / "install/manifest.json")
        artifacts = {}
        for name in ("yt-dlp", "deno", "ffmpeg"):
            record = manifest["tools"][name]
            artifact = self.root / (name + ".artifact")
            if record.get("member"):
                with zipfile.ZipFile(artifact, "w") as archive:
                    archive.writestr(record["member"], name.encode())
                    if name == "ffmpeg":
                        archive.writestr(record["member"].replace("ffmpeg.exe", "ffprobe.exe"), b"ffprobe")
            else:
                artifact.write_bytes(name.encode())
            artifacts[record["url"]] = artifact

        def tool_version(arguments, **kwargs):
            name = Path(arguments[0]).stem
            return subprocess.CompletedProcess(arguments, 0, manifest["tools"][name]["version"] + "\n")

        def checked(arguments, *, env=None):
            arguments = [str(arg) for arg in arguments]
            if failure == "sync" and "sync" in arguments:
                raise RuntimeError("sync failed")
            if "-Destination" in arguments:
                if failure == "launcher":
                    raise RuntimeError("launcher failed")
                Path(arguments[arguments.index("-Destination") + 1]).write_bytes(b"fixture launcher")

        for failure in ("sync", "launcher", None):
            with self.subTest(failure=failure):
                slot = root / "versions" / (failure or "success")
                (slot / "tools").mkdir(parents=True)
                with patch.object(setup, "verified_download", side_effect=lambda record, cache: artifacts[record["url"]]), \
                     patch.object(setup.subprocess, "run", side_effect=tool_version), \
                     patch.object(setup, "checked", side_effect=checked), \
                     patch.object(setup, "registry_path", return_value=("existing", 2)), \
                     patch.object(setup, "set_registry_path") as set_path:
                    if failure:
                        with self.assertRaisesRegex(RuntimeError, failure + " failed"):
                            setup.install(root, slot, source, config)
                        self.assertEqual((root / "active.txt").read_bytes(), b"previous-version")
                        self.assertFalse((slot / "owned.json").exists())
                        set_path.assert_not_called()
                    else:
                        with redirect_stdout(io.StringIO()) as output:
                            setup.install(root, slot, source, config)
                        self.assertIn("sd config import", output.getvalue())
                        self.assertIn("source''s checkout", output.getvalue())
                        self.assertNotIn("preserve private checkout settings", output.getvalue())
                        self.assertFalse((slot / "app/songdl.local.json").exists())
                        self.assertEqual(Path((root / "active.txt").read_text(encoding="utf-8")), slot)
                        self.assertTrue(setup.read_json(root / "registration.json")["path_added"])
                        self.assertIn("app/songdownloader/arguments.py", [p.replace("\\", "/") for p in setup.read_json(slot / "owned.json")])
                        self.assertEqual((root / "bin/sd.exe").read_bytes(), b"fixture launcher")
                self.assertEqual(settings.read_bytes(), b'{"output":"preserve"}')
                self.assertEqual(source_config.read_bytes(), b"preserve private checkout settings; never parse during setup")
                self.assertEqual((slot / "tools/ffprobe.exe").read_bytes(), b"ffprobe")


@unittest.skipUnless(os.name == "nt" and shutil.which("uv"), "Windows and uv required")
class InstalledLauncherTests(unittest.TestCase):
    def test_piped_yes_cannot_install_or_uninstall(self):
        repository = Path(__file__).resolve().parents[1]
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        with tempfile.TemporaryDirectory() as temporary:
            local = Path(temporary)
            env = {**os.environ, "LOCALAPPDATA": str(local), "APPDATA": str(local / "roaming")}
            result = subprocess.run([str(powershell), "-NoProfile", "-File", str(repository / "scripts/install-sd.ps1")],
                                    input="yes\n", env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 1)
            self.assertIn("interactive console", " ".join(result.stderr.split()))
            self.assertFalse((local / "SongDownloader").exists())
            root = local / "SongDownloader"
            root.mkdir()
            setup.write_json(root / "owner.json", setup.OWNER)
            (root / "active.txt").write_text("fixture")
            sentinel = root / "unrelated.txt"
            sentinel.write_text("preserve")
            result = subprocess.run([str(powershell), "-NoProfile", "-File", str(repository / "scripts/uninstall-sd.ps1")],
                                    input="yes\n", env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 1)
            self.assertIn("interactive console", " ".join(result.stderr.split()))
            self.assertEqual(sentinel.read_text(), "preserve")

    def test_native_launcher_forwards_arguments_cwd_and_exitcodes_without_shell(self):
        repository = Path(__file__).resolve().parents[1]
        scratch = repository / ".test-data"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="installed-launcher-", dir=scratch) as temporary:
            root = Path(temporary) / "Installation with spaces 音楽"
            slot = root / "versions/test"
            app = slot / "app"
            app.mkdir(parents=True)
            (root / "bin").mkdir()
            setup.checked([shutil.which("uv"), "venv", "--offline", "--python", sys.executable, app / ".venv"])
            (app / "songdl.py").write_text(
                "import json, os, sys\nprint(json.dumps([sys.argv[1:], os.getcwd()]))\nsys.exit(int(os.environ.get('SONGDL_TEST_EXIT','0')))\n")
            powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            launcher = root / "bin/sd.exe"
            setup.checked([powershell, "-NoProfile", "-File", repository / "scripts/build-launcher.ps1",
                           "-Source", repository / "install/launcher.cs", "-Destination", launcher])
            (root / "active.txt").write_text(str(slot.resolve()), encoding="utf-8")
            args = ['https://youtu.be/jNQXAC9IVRw?a=1&b=hello%20world!', 'quote"inside', 'trailing\\', '', '音楽']
            for code in (0, 1, 2, 130):
                result = subprocess.run([str(launcher), *args], cwd=scratch,
                                        env={**os.environ, "SONGDL_TEST_EXIT": str(code)},
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, code, result.stderr)
                arguments, cwd = json.loads(result.stdout)
                self.assertEqual(arguments, args)
                self.assertEqual(Path(cwd), scratch)
            shutil.copyfile(repository / "songdl.py", app / "songdl.py")
            shutil.copytree(repository / "songdownloader", app / "songdownloader",
                            ignore=shutil.ignore_patterns("__pycache__"))
            help_result = subprocess.run([str(launcher), "--help"], cwd=scratch, capture_output=True,
                                         text=True, encoding="utf-8", timeout=30)
            self.assertEqual(help_result.returncode, 0, help_result.stderr)
            self.assertTrue(help_result.stdout.startswith("Aufruf: songdl [url] [-h | --help]"))
            self.assertNotIn("\x1b", help_result.stdout)
            (root / "active.txt").write_text(str(repository))
            result = subprocess.run([str(launcher)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 1)
            self.assertIn("Invalid active", result.stderr)
