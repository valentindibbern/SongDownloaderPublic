"""Actual configurable destinations, approved saves and offline encoding evidence."""
from contextlib import redirect_stderr, redirect_stdout
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from mutagen.id3 import ID3, TIT2
from mutagen.mp3 import MP3

from songdownloader.cli import main
from songdownloader.filing import validate_template
from songdownloader.library import save_confirmed, target_path
from songdownloader.media import download, plan_download, download_arguments
from tests.source_fixtures import checked
from songdownloader.models import Candidate, Metadata, SourceResult
from songdownloader.selection import prepare_choices
from songdownloader.tools import ScriptError


class ConfigurablePathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.audio = self.root / "source.mp3"
        self.audio.write_bytes(b"retained")
        self.output = self.root / "Music"
        self.metadata = Metadata(title="Title", artist="Artist", albumartist="Album artist", album="Album", track=3, disc=2, date="2020-02-03")

    def test_all_presets_and_template_resolve_same_metadata_without_creating_folders(self):
        expected = {"album": "Album artist/Album/03- Title.mp3", "artist": "Album artist/03- Title.mp3", "flat": "03- Title.mp3"}
        for layout, relative in expected.items():
            self.assertEqual(target_path(self.output, self.audio, self.metadata, layout=layout).relative_to(self.output).as_posix(), relative)
        template = "{albumartist}/{year}/{disc_prefix}{track_prefix}{title}"
        result = target_path(self.output, self.audio, self.metadata, path_template=template)
        self.assertEqual(result.relative_to(self.output).as_posix(), "Album artist/2020/2- 03- Title.mp3")
        self.assertFalse(self.output.exists())

    def test_defaults_optional_fields_and_singles_preserve_filing_rules(self):
        metadata = Metadata(title="Title", artist="Artist", album="A single", release_type="single")
        self.assertEqual(target_path(self.output, self.audio, metadata).relative_to(self.output).as_posix(), "Artist/single/Title.mp3")
        result = target_path(self.output, self.audio, metadata, path_template="{albumartist}/{album}/{year}{disc_prefix}{track_prefix}{title}")
        self.assertEqual(result.relative_to(self.output).as_posix(), "Artist/single/Title.mp3")
        with self.assertRaises(ValueError):
            target_path(self.output, self.audio, metadata, path_template="{year}/{title}")
        with self.assertRaises(ScriptError):
            target_path(self.output, self.audio, Metadata(title="Title"), layout="flat")

    def test_template_rejects_traversal_unc_formatting_and_missing_title(self):
        for template in ("../{title}", "/{title}", "C:/{title}", "//server/{title}", "x\\{title}",
                         "{artist}//{title}", "{artist}/./{title}", "{artist}", "{unknown}/{title}",
                         "{title!r}", "{title:>20}", "{title[0]}", "{{title}}", "{title}.mp3", "{title}.MP3 .", "x\n/{title}"):
            with self.subTest(template=template):
                self.assertRaises(ValueError, validate_template, template)

    def test_metadata_is_sanitized_and_collisions_are_previewed_without_overwriting(self):
        metadata = Metadata(title="../../CON:Title", artist="../Artist", album="Album")
        result = target_path(self.output, self.audio, metadata, path_template="{albumartist}/{title}")
        self.assertTrue(result.is_relative_to(self.output))
        self.assertNotIn("..", result.parts)
        result.parent.mkdir(parents=True)
        result.write_bytes(b"unrelated")
        next_result = target_path(self.output, self.audio, metadata, path_template="{albumartist}/{title}")
        self.assertNotEqual(next_result, result)
        self.assertIn(" (2)", next_result.name)
        self.assertEqual(result.read_bytes(), b"unrelated")
        with self.assertRaises(ScriptError):
            target_path(self.output / ("x" * 180), self.audio, self.metadata)

    def test_unsafe_template_candidate_remains_unselectable_without_folders(self):
        source = SourceResult("Shazam", "results", "controlled", (Candidate("s", self.metadata, "controlled", True),))
        choices, recommendation, _ = prepare_choices((source,), self.output, self.audio, path_template="../{title}")
        self.assertFalse(choices[0].selectable)
        self.assertIsNone(recommendation)
        self.assertFalse(self.output.exists())

    def test_linked_destination_escape_and_post_preview_retargeting_are_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        self.output.mkdir()
        linked = self.output / "Album artist"
        try:
            linked.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Directory symlinks unavailable: {exc}")
        with self.assertRaises(ScriptError):
            target_path(self.output, self.audio, self.metadata)
        # An approved absolute path must not be followed through a newly inserted link.
        target = linked / "Title.mp3"
        with self.assertRaises(ScriptError):
            save_confirmed(self.audio, target, self.metadata)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(self.audio.read_bytes(), b"retained")

    def test_download_arguments_use_validated_quality_and_default_is_unchanged(self):
        cfg = {"downloads": self.root, "tools": {name: name for name in ("yt-dlp", "ffmpeg", "deno")}}
        for value in (None, "0", "9", "192k"):
            if value is not None:
                cfg["audio_quality"] = value
            command = download_arguments(plan_download(checked(), cfg), cfg["tools"])
            self.assertEqual(command[command.index("--audio-quality") + 1], (value or "0").upper())
            self.assertEqual(command[command.index("--use-extractors") + 1], "^youtube$")
        cfg["audio_quality"] = "999K"
        with patch("songdownloader.media.run") as runner:
            self.assertRaises(ValueError, download, "https://youtu.be/jNQXAC9IVRw", cfg)
            runner.assert_not_called()


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required for actual MP3 operations")
class ConfigurableFilingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.audio = self.root / "source.mp3"
        subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=1", "-q:a", "0", str(self.audio)], capture_output=True, check=True)

    def test_real_cli_override_save_matches_frozen_preview_and_does_not_persist_settings(self):
        config = self.root / "settings.json"
        config.write_text(json.dumps({"output": str(self.root / "library"), "layout": "album", "audio_quality": "8"}))
        before = config.read_bytes()
        metadata = Metadata(title="Title", artist="Artist", track=3)
        source = SourceResult("Shazam", "results", "controlled", (Candidate("s", metadata, "controlled", True),))
        with patch("songdownloader.cli.interactive_terminal", return_value=True), \
                patch("songdownloader.cli.find_tool", side_effect=lambda name, value: name), \
                patch("songdownloader.cli.download", return_value=self.audio) as downloader, \
                patch("songdownloader.recognition.identify", return_value=source), \
                patch("songdownloader.metadata.itunes_proposals", return_value=SourceResult("iTunes", "no_match", "controlled")), \
                patch("builtins.input", return_value="s"), redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            code = main(["--config", str(config), "https://youtu.be/jNQXAC9IVRw", "--layout", "flat", "--audio-quality", "192K"])
        self.assertEqual(code, 0)
        target = self.root / "library/03- Title.mp3"
        self.assertTrue(target.exists())
        self.assertFalse(self.audio.exists())
        # Long printed paths can wrap; removing line breaks restores all characters.
        self.assertIn(str(target), out.getvalue().replace("\n", ""))
        self.assertEqual(str(ID3(target)["TIT2"]), "Title")
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(downloader.call_args.args[1]["audio_quality"], "192K")
        self.assertGreater(MP3(target).info.length, 0)

    def test_real_cli_rejection_with_custom_template_preserves_audio_and_config(self):
        config = self.root / "settings.json"
        config.write_text(json.dumps({"output": str(self.root / "library")}))
        original = self.audio.read_bytes()
        metadata = Metadata(title="Title", artist="Artist")
        source = SourceResult("Shazam", "results", "controlled", (Candidate("s", metadata, "controlled", True),))
        with patch("songdownloader.cli.interactive_terminal", return_value=True), \
                patch("songdownloader.cli.find_tool", side_effect=lambda name, value: name), \
                patch("songdownloader.cli.download", return_value=self.audio), \
                patch("songdownloader.recognition.identify", return_value=source), \
                patch("songdownloader.metadata.itunes_proposals", return_value=SourceResult("iTunes", "no_match", "controlled")), \
                patch("builtins.input", return_value="n"), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = main(["--config", str(config), "https://youtu.be/jNQXAC9IVRw", "--path-template", "{albumartist}/{title}"])
        self.assertEqual(code, 1)
        self.assertEqual(self.audio.read_bytes(), original)
        self.assertFalse((self.root / "library").exists())

    @unittest.skipUnless(shutil.which("yt-dlp"), "yt-dlp required for offline conversion integration")
    def test_actual_ytdlp_quality_conversion_on_loopback_fixture(self):
        wav = self.root / "tone.wav"
        subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(self.audio), str(wav)],
                       check=True, capture_output=True)
        class QuietHandler(SimpleHTTPRequestHandler):
            def log_message(self, *args): pass
        handler = functools.partial(QuietHandler, directory=str(self.root))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for quality in ("0", "192K"):
                destination = self.root / f"converted-{quality}.%(ext)s"
                result = subprocess.run([shutil.which("yt-dlp"), "--ignore-config", "--no-plugin-dirs", "--use-extractors", "generic",
                                         "--proxy", "", "--no-js-runtimes", "--no-playlist", "--extract-audio", "--audio-format", "mp3", "--audio-quality", quality,
                                         "--ffmpeg-location", str(Path(shutil.which("ffmpeg")).parent), "--output", str(destination),
                                         "--", f"http://127.0.0.1:{server.server_port}/tone.wav"], capture_output=True, text=True, encoding="utf-8", timeout=40)
                self.assertEqual(result.returncode, 0, result.stderr)
                audio = self.root / f"converted-{quality}.mp3"
                self.assertGreater(MP3(audio).info.length, 0)
                decode = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-i", str(audio), "-f", "null", "-"], capture_output=True)
                self.assertEqual(decode.returncode, 0, decode.stderr)
                if quality == "192K":
                    self.assertAlmostEqual(MP3(audio).info.bitrate, 192000, delta=1000)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
