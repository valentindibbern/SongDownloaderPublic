"""Existing download, config and cancellation guarantees."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from songdownloader.config import find_tool, load_settings
from songdownloader.media import download
from songdownloader.tools import ScriptError, options, stop
from tests.source_fixtures import checked


class ScriptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_optional_config_resolves_paths_and_tolerates_unknown_tools(self):
        config = self.root / "songdl.local.json"
        config.write_text('{"output":"Musik","downloads":"Downloads","tools":{"obsolete-tool":"old"}}', encoding="utf-8")
        self.assertEqual(load_settings(config)["output"], self.root / "Musik")
        self.assertFalse((self.root / "Musik").exists())
        config.write_text('{"tools":[]}', encoding="utf-8")
        with self.assertRaises(ValueError):
            load_settings(config)

    def test_current_tools_resolve_from_path_or_explicit_files_and_report_missing(self):
        for name in ("yt-dlp", "ffmpeg", "deno"):
            with self.subTest(name=name), patch("songdownloader.config.shutil.which", return_value="found") as lookup:
                self.assertEqual(find_tool(name), "found")
                lookup.assert_called_once_with(name)
        executable = self.root / "configured tool.exe"
        executable.write_bytes(b"controlled fixture; never executed")
        with patch("songdownloader.config.shutil.which", return_value=None):
            self.assertEqual(find_tool("ffmpeg", str(executable)), str(executable.resolve()))
            for configured in ("", str(self.root / "missing.exe")):
                with self.subTest(configured=configured), self.assertRaisesRegex(ValueError, "ffmpeg nicht gefunden.*songdl.local.json"):
                    find_tool("ffmpeg", configured)
        with patch("songdownloader.config.shutil.which", return_value="configured-on-path") as lookup:
            self.assertEqual(find_tool("ffmpeg", "custom-ffmpeg"), "configured-on-path")
            lookup.assert_called_once_with("custom-ffmpeg")

    def test_download_populates_context_from_the_approved_probe(self):
        audio = self.root / "Titel.mp3"
        audio.write_bytes(b"test")
        cfg = {"downloads": self.root, "tools": {name: name for name in ("yt-dlp", "ffmpeg", "deno")}}
        info = {}
        with patch("songdownloader.media.probe", return_value=checked()), \
             patch("songdownloader.cli.interactive_terminal", return_value=True), \
             patch("builtins.input", return_value="j"), patch("songdownloader.media.execute_download", return_value=audio.resolve()):
            self.assertEqual(download("https://youtu.be/jNQXAC9IVRw", cfg, info), audio.resolve())
        self.assertEqual(info["title"], "Context")
        self.assertEqual(info["duration"], 3)

    def test_rejected_probe_is_a_failure(self):
        cfg = {"downloads": self.root, "tools": {name: name for name in ("yt-dlp", "ffmpeg", "deno")}}
        with patch("songdownloader.media.probe", side_effect=ScriptError("No single item")), self.assertRaises(ScriptError):
            download("https://youtu.be/jNQXAC9IVRw", cfg)


class ProcessTests(unittest.TestCase):
    def test_aborting_an_owned_tool_waits_for_its_exit(self):
        with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], **options(hidden=True)) as process:
            stop(process)
            self.assertIsNotNone(process.poll())


if __name__ == "__main__":
    unittest.main()
