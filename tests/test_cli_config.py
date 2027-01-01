"""Public CLI/configuration contracts, real configuration files and recovery."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from songdownloader import installation
from songdownloader.cli import main, parse_invocation
from songdownloader.config import load_settings, settings_report
from songdownloader.config_commands import propose_change, publish_change, show_change
from songdownloader.settings import BITRATES
from songdownloader.settings import SETTINGS
from songdownloader.helptext import manual
from songdownloader.terminal import columns, strip_escapes


class HelpOutputTests(unittest.TestCase):
    def render(self, *arguments, tty=False, width=80, no_color=False):
        class Console(io.StringIO):
            def isatty(self):
                return tty

        stream = Console()
        environment = {"TERM": "xterm", **({"NO_COLOR": ""} if no_color else {})}
        with redirect_stdout(stream), patch.dict(os.environ, environment, clear=True), \
             patch("songdownloader.terminal.os.name", "posix"), \
             patch("songdownloader.cli_help.terminal_width", return_value=width):
            with self.assertRaises(SystemExit) as exited:
                main([*arguments, "--help"])
        self.assertEqual(exited.exception.code, 0)
        return stream.getvalue()

    def test_help_usage_alias_groups_and_option_columns(self):
        text = self.render()
        usage = text.splitlines()[0]
        self.assertTrue(usage.startswith("Aufruf: songdl [url] "))
        for group in ("[-h | --help]", "[-v | --version]", "[-d | --debug]", "[OPTIONEN]"):
            self.assertIn(group, usage)
        self.assertIn("songdl [--config DATEI] config", text)
        self.assertIn("songdl --update [PAKET] | songdl --uninstall", text)
        self.assertIn("[--manual | --examples]", text)
        self.assertIn("[--layout {album,artist,flat} | --path-template VORLAGE]", text)
        table = text.split("Optionen:\n", 1)[1].split("\n\n", 1)[0].splitlines()
        headers = table[0]
        short, long, value, description = (headers.index(name) for name in ("Kurz", "Lang", "Wert", "Beschreibung"))
        for long_name, expected_short, expected_value in (
            ("--help", "-h", ""), ("--config", "", "DATEI"), ("--update", "", "[PAKET]"),
            ("--layout", "", "{album,artist,flat}"),
        ):
            (row,) = [line for line in table[1:] if line[long:value].strip() == long_name]
            self.assertEqual(row[short:long].strip(), expected_short)
            self.assertEqual(row[value:description].strip(), expected_value)
            self.assertTrue(row[description:])
        self.assertIn("{KEY WERT}", self.render("config", "set").splitlines()[0])

    def test_syntax_colors_stay_inside_groups_and_can_be_disabled(self):
        plain = self.render()
        colored = self.render(tty=True)
        self.assertIn("[\x1b[33murl\x1b[39m]", colored)
        self.assertIn("[\x1b[32m-h\x1b[39m | \x1b[36m--help\x1b[39m]", colored)
        self.assertIn("[\x1b[36m--config\x1b[39m \x1b[33mDATEI\x1b[39m]", colored)
        self.assertIn("[\x1b[33mPAKET\x1b[39m]", colored)
        self.assertEqual(strip_escapes(colored), plain)
        self.assertEqual(self.render(tty=True, no_color=True), plain)
        self.assertNotIn("\x1b", plain)

    def test_narrow_help_preserves_fields_and_wraps_within_width(self):
        for width in (32, 58):
            with self.subTest(width=width):
                text = self.render(tty=True, width=width, no_color=True)
                self.assertIn("--layout", text)
                self.assertIn("{album,artist,flat}", text)
                self.assertIn("Konfigurationsdatei zuerst angeben", " ".join(text.split()))
                self.assertTrue(all(columns(line) <= width for line in text.splitlines()), repr(text))


class ConfigCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.path = self.root / "songdl.local.json"
        self.patch_project = patch.object(installation, "PROJECT", self.root)
        self.patch_project.start()
        self.addCleanup(self.patch_project.stop)
        self.patch_music = patch("songdownloader.config.music_folder", return_value=self.root / "Music")
        self.patch_music.start()
        self.addCleanup(self.patch_music.stop)

    def call(self, args, *, answer="n", interactive=False):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("songdownloader.cli.interactive_terminal", return_value=interactive), \
                patch("builtins.input", side_effect=answer if isinstance(answer, BaseException) else None,
                      return_value=answer if not isinstance(answer, BaseException) else None):
            try:
                code = main(args)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def store(self, values):
        self.path.write_text(json.dumps(values), encoding="utf-8")

    def test_no_arguments_show_short_usage_without_loading_settings(self):
        with patch("songdownloader.cli.load_settings", side_effect=AssertionError("settings")):
            code, out, err = self.call([])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn('songdl "URL"', err)
        self.assertIn("songdl --help", err)
        self.assertEqual(len(err.splitlines()), 2)

    def test_reads_missing_default_without_tools_network_logs_or_directories(self):
        with patch("songdownloader.cli.find_tool", side_effect=AssertionError("tool execution")), \
                patch("songdownloader.cli.download", side_effect=AssertionError("download")), \
                patch("songdownloader.cli.Diagnostics", side_effect=AssertionError("logs")):
            code, text, err = self.call(["config", "show", "--json"])
        self.assertEqual(code, 0, err)
        report = json.loads(text)
        self.assertFalse(report["exists"])
        self.assertEqual(report["values"]["downloads"], str(self.root / "Music/downloads"))
        self.assertEqual(report["origins"]["audio_quality"], "default")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_reads_hide_unrelated_values_and_legacy_tool_names(self):
        self.store({"output": "library", "credentials": {"token": "private"}, "tools": {"obsolete-tool": "old-private"}})
        code, text, err = self.call(["config", "show", "--json"])
        self.assertEqual(code, 0, err)
        self.assertNotIn("private", text)
        self.assertNotIn("obsolete-tool", text)
        self.assertEqual(json.loads(text)["origins"]["output"], "config")
        self.assertEqual(self.call(["config", "get", "audio_quality"])[:2], (0, "0\n"))
        self.assertEqual(self.call(["config", "get", "unknown"])[0], 2)

    def test_human_report_distinguishes_inherited_and_independent_downloads(self):
        code, text, err = self.call(["config", "show"])
        self.assertEqual(code, 0, err)
        self.assertIn(f"downloads: {self.root / 'Music/downloads'} [aus output abgeleitet]", text)
        self.assertLess(text.index("output:"), text.index("audio_quality:"))
        self.assertLess(text.index("layout:"), text.index("Werkzeuge"))
        self.store({"output": "library", "downloads": "library/downloads"})
        code, text, err = self.call(["config", "show"])
        self.assertEqual(code, 0, err)
        self.assertIn(f"downloads: {self.root / 'library/downloads'} [separat eingestellt]", text)

    def test_installed_defaults_survive_explicit_config_selection(self):
        (self.root / "installation.json").write_text(json.dumps({"tools": {"ffmpeg": "managed-ffmpeg"}}))
        self.store({"tools": {"deno": "chosen-deno"}})
        code, text, err = self.call(["--config", str(self.path), "config", "show", "--json"])
        report = json.loads(text)
        self.assertEqual(code, 0, err)
        self.assertEqual(report["values"]["tools"]["ffmpeg"], "managed-ffmpeg")
        self.assertEqual(report["origins"]["tools.ffmpeg"], "installed")
        self.assertEqual(report["origins"]["tools.deno"], "config")

    def test_override_precedence_and_path_bases_preserve_cwd_and_file(self):
        self.store({"output": "stored", "audio_quality": "8", "tools": {"ffmpeg": "bin/ffmpeg.exe"}})
        before = self.path.read_bytes()
        caller = self.root / "caller"
        caller.mkdir()
        old_cwd = Path.cwd()
        try:
            os.chdir(caller)
            cfg = load_settings(self.path, overrides={"output": "override", "audio_quality": "192k", "tools.deno": "./deno.exe"})
            self.assertEqual(Path.cwd(), caller)
            self.assertEqual(cfg["output"], caller / "override")
            self.assertEqual(cfg["downloads"], caller / "override/downloads")
            self.assertEqual(cfg["audio_quality"], "192K")
            self.assertEqual(cfg["tools"]["ffmpeg"], str(self.root / "bin/ffmpeg.exe"))
            self.assertEqual(cfg["tools"]["deno"], str(caller / "deno.exe"))
            self.store({"downloads": "independent"})
            cfg = load_settings(self.path, overrides={"output": "override"})
            self.assertEqual(cfg["downloads"], self.root / "independent")
        finally:
            os.chdir(old_cwd)
        self.path.write_bytes(before)
        self.assertFalse((caller / "override").exists())

    def test_invalid_quality_settings_and_ambiguous_combinations_fail_without_media(self):
        with patch("songdownloader.cli.download", side_effect=AssertionError("download")):
            for args in (["--audio-quality", "10", "https://youtu.be/jNQXAC9IVRw"],
                         ["--layout", "flat", "--path-template", "{title}", "https://youtu.be/jNQXAC9IVRw"],
                         ["config", "show", "--output", "other"],
                         ["config", "show", "--verbose"],
                         ["--verbose", "--manual"],
                         ["--manual", "https://youtu.be/jNQXAC9IVRw"],
                         ["https://youtu.be/jNQXAC9IVRw", "--config", str(self.path)],
                         ["config", "set", "tools.ffmpeg", "bad\nprogram"]):
                with self.subTest(args=args):
                    self.assertEqual(self.call(args)[0], 2)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_missing_explicit_and_malformed_settings_fail_without_repair(self):
        code, text, err = self.call(["--config", str(self.path), "config", "show"])
        self.assertEqual(code, 2)
        self.assertIn(str(self.path), err)
        self.path.write_bytes(b"{broken")
        for args in (["config", "show"], ["config", "set", "audio_quality", "2"]):
            self.assertEqual(self.call(args, answer="yes", interactive=True)[0], 2)
        self.assertEqual(self.path.read_bytes(), b"{broken")
        self.assertFalse(list(self.root.glob(".songdl-config-*")))

    def test_all_information_modes_work_with_broken_config_and_without_site_packages(self):
        self.path.write_bytes(b"invalid")
        repo = Path(__file__).resolve().parents[1]
        commands = (["--help"], ["--version"], ["--manual"], ["--examples"], ["help", "config"],
                    ["help", "audio"], ["help", "paths"], ["help", "sources"], ["help", "diagnostics"])
        for args in commands:
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, "-S", str(repo / "songdl.py"), "--config", str(self.path), *args],
                                        cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(result.stdout)
        self.store({"output": "safe"})
        result = subprocess.run([sys.executable, "-S", str(repo / "songdl.py"), "--config", str(self.path), "config", "show", "--json"],
                                cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["values"]["output"], str(self.root / "safe"))
        self.assertFalse((self.root / "safe").exists())

    def test_quality_subset_is_validated_as_text(self):
        reference = Path(__file__).resolve().parents[1] / "docs/cli-reference.md"
        reference_text = reference.read_text(encoding="utf-8")
        for setting in SETTINGS:
            self.assertIn(setting.flag, manual())
            self.assertIn(setting.flag, reference_text)
        for bitrate in BITRATES:
            self.assertIn(bitrate, manual())
            self.assertIn(bitrate, reference_text)
        for value in [*map(str, range(10)), *BITRATES]:
            self.store({"audio_quality": value})
            self.assertEqual(load_settings(self.path)["audio_quality"], value)
        for values in ({"audio_quality": 0}, {"audio_quality": "127K"}, {"output": []}, {"tools": []},
                       {"tools": {"ffmpeg": None}}, {"layout": "custom"}, {"path_template": "../{title}"}):
            with self.subTest(values=values):
                self.store(values)
                self.assertRaises(ValueError, load_settings, self.path)

    def test_rejection_enter_eof_cancel_and_redirected_yes_preserve_original_bytes(self):
        self.path.write_bytes(b'{ "output" : "old", "other": true }\n')
        original = self.path.read_bytes()
        for answer, interactive, expected in (("n", True, 1), ("", True, 1), (EOFError(), True, 1),
                                               (KeyboardInterrupt(), True, 130), ("yes", False, 1)):
            with self.subTest(answer=answer, interactive=interactive):
                code, text, err = self.call(["config", "set", "output", "new"], answer=answer, interactive=interactive)
                self.assertEqual(code, expected, err)
                self.assertIn(str(self.path), text)
                self.assertIn("downloads", text)
                self.assertEqual(self.path.read_bytes(), original)
                self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["songdl.local.json"])

    def test_real_pipe_cannot_confirm_config_writes(self):
        self.store({"audio_quality": "0"})
        original = self.path.read_bytes()
        repo = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, str(repo / "songdl.py"), "--config", str(self.path), "config", "set", "audio_quality", "3"],
                                input="yes\n", cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(list(self.root.glob(".songdl-config-*")))

    def test_positive_write_preserves_legacy_unknown_fields_and_recovers_original(self):
        original = b'{ "audio_quality":"0", "legacy": {"token":"private"}, "tools":{"obsolete-tool":"old"} }\n'
        self.path.write_bytes(original)
        code, text, err = self.call(["config", "set", "audio_quality", "192k"], answer="Ja", interactive=True)
        self.assertEqual(code, 0, err)
        data = json.loads(self.path.read_text())
        self.assertEqual(data["audio_quality"], "192K")
        self.assertEqual(data["legacy"], {"token": "private"})
        self.assertEqual(data["tools"], {"obsolete-tool": "old"})
        self.assertNotIn("private", text)
        backups = list(self.root.glob(".songdl-config-backup-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), original)
        self.assertIn(str(backups[0]), text)
        self.assertFalse(list(self.root.glob(".songdl-config-work-*")))
        self.assertFalse((self.root / "Music").exists())

    def test_reset_fallback_and_layout_template_coupled_changes_are_previewed(self):
        self.store({"audio_quality": "7", "downloads": "keep", "layout": "flat"})
        change = propose_change(self.path, "set", "path_template", "{albumartist}/{title}")
        self.assertEqual(change.after["values"]["layout"], "custom")
        stream = io.StringIO()
        with redirect_stdout(stream): show_change(change)
        self.assertIn("layout", stream.getvalue())
        self.assertIn(str(self.root / "Music/Albumkünstler/Beispieltitel.mp3"), stream.getvalue())
        publish_change(change)
        self.assertEqual(json.loads(self.path.read_text())["layout"], "custom")
        code, text, err = self.call(["config", "set", "layout", "artist"], answer="yes", interactive=True)
        self.assertEqual(code, 0, err)
        self.assertIn(str(self.root / "Music/Albumkünstler/03- Beispieltitel.mp3"), text)
        self.assertNotIn("path_template", json.loads(self.path.read_text()))
        code, _, err = self.call(["config", "reset", "audio_quality"], answer="yes", interactive=True)
        self.assertEqual(code, 0, err)
        self.assertEqual(settings_report(self.path)["values"]["audio_quality"], "0")
        self.assertEqual(json.loads(self.path.read_text())["downloads"], "keep")

    def test_new_parent_requires_consent_and_noop_never_creates_it(self):
        (self.root / "installation.json").write_text(json.dumps({"config": str(self.root / "new/config.json")}))
        self.assertEqual(self.call(["config", "reset", "audio_quality"])[0], 0)
        self.assertFalse((self.root / "new").exists())
        self.assertEqual(self.call(["config", "set", "audio_quality", "3"])[0], 1)
        self.assertFalse((self.root / "new").exists())
        code, text, err = self.call(["config", "set", "audio_quality", "3"], answer="j", interactive=True)
        self.assertEqual(code, 0, err)
        self.assertIn("Eltern", text)
        self.assertEqual(json.loads((self.root / "new/config.json").read_text())["audio_quality"], "3")
        self.assertFalse(list((self.root / "new").glob(".songdl-config-backup-*")))

    def test_explicit_new_config_set_creates_only_the_reviewed_config_parent(self):
        path = self.root / "chosen/settings.json"
        args = ["--config", str(path), "config", "set", "output", str(self.root / "audio")]
        self.assertEqual(self.call(args)[0], 1)
        self.assertFalse(path.parent.exists())
        code, text, err = self.call(args, interactive=True, answer="yes")
        self.assertEqual(code, 0, err)
        self.assertIn(str(path), text)
        self.assertEqual(json.loads(path.read_text())["output"], str(self.root / "audio"))
        self.assertFalse((self.root / "audio").exists())

    def test_linked_config_paths_are_never_written(self):
        self.store({"audio_quality": "1"})
        original = self.path.read_bytes()
        alias = self.root / "alias.json"
        try:
            alias.symlink_to(self.path)
        except OSError as exc:
            self.skipTest(f"File symlinks unavailable: {exc}")
        self.assertEqual(self.call(["--config", str(alias), "config", "set", "audio_quality", "2"], interactive=True, answer="yes")[0], 1)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(list(self.root.glob(".songdl-config-*")))

    def test_stored_relative_path_becoming_absolute_is_visible_even_if_effective_equal(self):
        self.store({"output": "Music"})
        change = propose_change(self.path, "set", "output", str(self.root / "Music"))
        self.assertEqual(change.before["values"]["output"], change.after["values"]["output"])
        out = io.StringIO()
        with redirect_stdout(out): show_change(change)
        self.assertIn("Speicherwert output", out.getvalue())

    def test_concurrent_change_before_and_during_publish_is_retained(self):
        self.store({"audio_quality": "0"})
        change = propose_change(self.path, "set", "audio_quality", "5")
        self.path.write_bytes(b'{"audio_quality":"8"}')
        self.assertRaises(OSError, publish_change, change)
        self.assertEqual(self.path.read_bytes(), b'{"audio_quality":"8"}')
        self.assertFalse(change.work.exists())
        change = propose_change(self.path, "set", "audio_quality", "5")
        from songdownloader.config_commands import write_exclusive
        def write_then_edit(path, data, mode=0o600):
            write_exclusive(path, data, mode)
            if path == change.work:
                self.path.write_bytes(b'{"audio_quality":"9"}')
        with patch("songdownloader.config_commands.write_exclusive", side_effect=write_then_edit):
            with self.assertRaises(OSError) as failure: publish_change(change)
        self.assertEqual(self.path.read_bytes(), b'{"audio_quality":"9"}')
        self.assertEqual(change.backup.read_bytes(), b'{"audio_quality":"8"}')
        self.assertTrue(change.work.exists())
        self.assertIn(str(change.work), str(failure.exception))

    def test_backup_collision_replace_failure_and_interrupt_preserve_source_and_recovery(self):
        self.store({"audio_quality": "1"})
        original = self.path.read_bytes()
        change = propose_change(self.path, "set", "audio_quality", "5")
        change.backup.write_bytes(b"unrelated")
        self.assertRaises(OSError, publish_change, change)
        self.assertEqual(change.backup.read_bytes(), b"unrelated")
        self.assertEqual(self.path.read_bytes(), original)
        for failure in (PermissionError("denied"), KeyboardInterrupt()):
            change = propose_change(self.path, "set", "audio_quality", "5")
            with patch("songdownloader.config_commands.os.replace", side_effect=failure):
                expected = KeyboardInterrupt if isinstance(failure, KeyboardInterrupt) else OSError
                with self.assertRaises(expected): publish_change(change)
            self.assertEqual(self.path.read_bytes(), original)
            self.assertEqual(change.backup.read_bytes(), original)
            self.assertTrue(change.work.exists())

    def test_first_write_and_noop_leave_existing_backup_unchanged(self):
        self.store({"audio_quality": "3"})
        self.assertEqual(self.call(["config", "set", "audio_quality", "3"])[0], 0)
        self.assertFalse(list(self.root.glob(".songdl-config-*")))
        unknown = self.root / ".songdl-config-backup-existing.json"
        unknown.write_bytes(b"keep")
        self.assertEqual(self.call(["config", "set", "audio_quality", "4"], answer="y", interactive=True)[0], 0)
        self.assertEqual(unknown.read_bytes(), b"keep")

    def test_layout_and_template_overrides_replace_stored_counterpart_without_saving(self):
        self.store({"layout": "custom", "path_template": "{title}"})
        self.assertEqual(load_settings(self.path, overrides={"layout": "flat"})["path_template"], "")
        self.store({"layout": "artist"})
        cfg = load_settings(self.path, overrides={"path_template": "{title}"})
        self.assertEqual(cfg["layout"], "custom")
        self.assertEqual(json.loads(self.path.read_text()), {"layout": "artist"})
        self.assertRaises(ValueError, load_settings, self.path, overrides={"layout": "flat", "path_template": "{title}"})

    def test_config_path_marker_is_global_first_and_double_dash_values_are_preserved(self):
        args = parse_invocation(["--config", str(self.path), "config", "set", "output", "--", "-folder"])
        self.assertEqual(args.value, "-folder")
        args = parse_invocation(["--config=" + str(self.path), "--audio-quality=192K", "https://youtu.be/jNQXAC9IVRw", "--layout", "flat"])
        self.assertEqual(args.overrides, {"audio_quality": "192K", "layout": "flat"})
