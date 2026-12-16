"""Offline Windows launcher contracts using the real uv executable."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.name == "nt" and shutil.which("uv"), "Windows and uv required")
class UvLauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repository = Path(__file__).resolve().parents[1]
        scratch = cls.repository / ".test-data"
        scratch.mkdir(exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(prefix="uv-launch-", dir=scratch)
        cls.root = Path(cls.temp.name).resolve()
        assert cls.root.is_relative_to(scratch.resolve())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.project = cls.root / "Project with spaces – 音楽"
        cls.project.mkdir()
        cls.foreign = cls.root / "Other project"
        cls.foreign.mkdir()
        (cls.foreign / "pyproject.toml").write_text('[project]\nname="foreign"\nversion="9.9"\n', encoding="utf-8")
        (cls.foreign / ".python-version").write_text("0.0.0\n", encoding="utf-8")
        cls.foreign_env = cls.foreign / ".venv"
        cls.foreign_env.mkdir()
        (cls.foreign_env / "sentinel").write_text("preserve", encoding="utf-8")
        for name in ("songdl.cmd", "pyproject.toml", "uv.lock", ".python-version"):
            shutil.copy2(cls.repository / name, cls.project / name)
        cls.expected_python = [int(part) for part in (cls.project / ".python-version").read_text().strip().split(".")]
        (cls.project / "songdl.py").write_text(
            "import json, os, sys\n"
            "print(json.dumps({'args': sys.argv[1:], 'cwd': os.getcwd(), 'python': sys.executable, "
            "'version': list(sys.version_info[:3])}))\n"
            "sys.exit(int(os.environ.get('SONGDL_TEST_EXIT', '0')))\n", encoding="utf-8")
        cls.env = os.environ.copy()
        for name in ("UV_PROJECT_ENVIRONMENT", "UV_PROJECT", "UV_WORKING_DIRECTORY", "UV_PYTHON"):
            cls.env.pop(name, None)
        cls.env.update(UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never", VIRTUAL_ENV=str(cls.foreign_env))
        result = subprocess.run([shutil.which("uv"), "sync", "--locked", "--project", str(cls.project)],
                                env=cls.env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode:
            raise RuntimeError("Fresh offline launcher fixture could not sync: " + result.stderr)

    def launch(self, *args, env=None):
        # Quote each known test argument exactly once; no CALL/re-expansion chain.
        command = '"' + '" "'.join([str(self.project / "songdl.cmd"), *args]) + '"'
        return subprocess.run(f'"{os.environ["COMSPEC"]}" /d /v:off /s /c "{command}"',
                              cwd=self.foreign, env=env or self.env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=30)

    def test_foreign_project_active_env_unicode_paths_and_url_arguments(self):
        url = "https://www.youtube.com/watch?v=jNQXAC9IVRw&list=RD123&t=3&si=hello%20world!"
        for args in (("-d", url), (url, "--debug"), ("--help",), ("--version",),
                     ("--config", "relative settings.json", "config", "show", "--json"),
                     ("config", "set", "tools.ffmpeg", ""),
                     (url, "--audio-quality", "192K", "--path-template", "{albumartist}/{title}")):
            with self.subTest(args=args):
                result = self.launch(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                row = json.loads(result.stdout)
                self.assertEqual(row["args"], list(args))
                self.assertEqual(Path(row["cwd"]), self.foreign)
                self.assertEqual(Path(row["python"]), self.project / ".venv" / "Scripts" / "python.exe")
                self.assertEqual(row["version"], self.expected_python)
        self.assertEqual((self.foreign_env / "sentinel").read_text(encoding="utf-8"), "preserve")
        self.assertFalse((self.foreign_env / "pyvenv.cfg").exists())
        self.assertFalse((self.project / "logs").exists())

    def test_exitcodes_are_forwarded(self):
        for code in (0, 1, 2, 130):
            with self.subTest(code=code):
                result = self.launch("--version", env={**self.env, "SONGDL_TEST_EXIT": str(code)})
                self.assertEqual(result.returncode, code, result.stderr)

    def test_missing_uv_has_installation_hint_and_no_python_fallback(self):
        result = self.launch("--version", env={**self.env, "PATH": str(Path(os.environ["SystemRoot"]) / "System32")})
        self.assertEqual(result.returncode, 1)
        self.assertIn("uv is required", result.stderr)
        self.assertNotIn('"python"', result.stdout)

    def test_stale_lock_is_rejected_without_modifying_it(self):
        # A cold locked sync caches wheels but not the index metadata needed
        # to resolve a changed project offline. Isolate the lock contract.
        project = self.root / "stale lock"
        project.mkdir()
        for name in ("songdl.cmd", "songdl.py", ".python-version"):
            shutil.copy2(self.project / name, project / name)
        project_file = project / "pyproject.toml"
        project_file.write_text('[project]\nname="fixture"\nversion="1.0"\nrequires-python=">=3.11"\n')
        subprocess.run([shutil.which("uv"), "lock", "--offline", "--project", project], env=self.env, check=True)
        lock = (project / "uv.lock").read_bytes()
        project_file.write_text(project_file.read_text().replace('version="1.0"', 'version="2.0"'))
        with patch.object(self, "project", project):
            result = self.launch("--version")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("lockfile", result.stderr.lower())
        self.assertEqual((project / "uv.lock").read_bytes(), lock)

    def test_python_download_disabled_reports_missing_requested_interpreter(self):
        result = self.launch("--version", env={**self.env, "UV_PYTHON": "0.0.0"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("0.0.0", result.stderr)

    def test_empty_environment_and_cache_fail_clearly_offline(self):
        result = self.launch("--version", env={**self.env,
                             "UV_PROJECT_ENVIRONMENT": str(self.root / "empty-environment"),
                             "UV_CACHE_DIR": str(self.root / "empty-cache"),
                             "UV_PYTHON": sys._base_executable})
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue("offline" in result.stderr.lower() or "network" in result.stderr.lower(), result.stderr)
        self.assertNotIn('"args"', result.stdout)

    def test_redirected_null_and_pipe_are_not_interactive_consoles(self):
        for mode in ("null", "pipe"):
            with self.subTest(mode=mode):
                kwargs = {"stdin": subprocess.DEVNULL} if mode == "null" else {"input": ""}
                result = subprocess.run([sys.executable, "-c",
                    "from songdownloader.cli import interactive_terminal; print(interactive_terminal())"],
                    cwd=self.repository, capture_output=True, text=True, timeout=10, **kwargs)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), "False")


if __name__ == "__main__":
    unittest.main()
