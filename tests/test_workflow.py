from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from mutagen.id3 import ID3, APIC, COMM, TALB, TIT2, TXXX
from songdownloader.cli import main
from songdownloader.selection import select
from songdownloader.library import component, save_confirmed, target_path
from songdownloader.metadata import Candidate, Metadata, SourceResult, itunes_proposals
from songdownloader.recognition import proposal
from shazamio.exceptions import RateLimited
from songdownloader.tools import ScriptError


def shazam(metadata):
    return SourceResult("Shazam", "results", "controlled", (Candidate("s", metadata, "controlled", True),))


def stable(result):
    return any(candidate.eligible for candidate in result.candidates)


class RecognitionTests(unittest.TestCase):
    def answer(self, key="1", title="Song"):
        return {"matches": [{"id": key}], "track": {"key": key, "title": title,
                "subtitle": "Artist", "hub": {"adamid": "123"}}}

    def test_two_matching_samples_identify_song(self):
        result = proposal([self.answer(), self.answer(), {"matches": []}], 180)
        self.assertTrue(stable(result))
        self.assertEqual(result.candidates[0].metadata.apple_id, "123")

    def test_conflicting_samples_do_not_name_entire_file(self):
        self.assertFalse(stable(proposal([self.answer(), self.answer("2")], 180)))

    def test_single_match_is_not_enough_for_longer_audio(self):
        self.assertFalse(stable(proposal([self.answer(), {"matches": []}], 180)))

    def test_short_audio_can_use_one_sample(self):
        self.assertTrue(stable(proposal([self.answer()], 15)))

    def test_missing_or_invalid_matches_are_protocol_errors(self):
        for answer in ({}, {"matches": None}, {"matches": {}}, {"matches": [1]}):
            with self.subTest(answer=answer), self.assertRaises(ScriptError):
                proposal([answer], 180)

    def test_empty_matches_never_trusts_stray_track(self):
        answer = self.answer()
        answer["matches"] = []
        self.assertFalse(stable(proposal([answer], 180)))

    def test_rate_limit_is_reported_immediately_as_service_error(self):
        from songdownloader.recognition import identify
        with patch("songdownloader.recognition.MP3", return_value=Mock(info=Mock(length=180))), \
             patch("songdownloader.recognition.extract_sample"), \
             patch("songdownloader.recognition.recognize_samples", new=AsyncMock(side_effect=RateLimited("rate limited"))):
            with self.assertRaisesRegex(ScriptError, "HTTP 429"):
                identify(Path("test.mp3"), "ffmpeg")

    def test_long_set_is_not_named_after_a_short_excerpt(self):
        from songdownloader.recognition import identify
        with patch("songdownloader.recognition.MP3", return_value=Mock(info=Mock(length=915))), \
             patch("songdownloader.recognition.extract_sample") as extract:
            self.assertFalse(stable(identify(Path("set.mp3"), "ffmpeg")))
        extract.assert_not_called()


class PathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.audio = self.root / "Downloads" / "Original [id].mp3"
        self.output = self.root / "Music"

    def path(self, **fields):
        return target_path(self.output, self.audio, Metadata(**fields)).relative_to(self.output).as_posix()

    def test_albumartist_album_and_track_path(self):
        self.assertEqual(self.path(title="Titel", artist="Artist", albumartist="Album Artist", album="Album", track=3),
                         "Album Artist/Album/03- Titel.mp3")

    def test_single_overrides_album_and_missing_album_uses_single(self):
        self.assertEqual(self.path(title="Titel", artist="Artist", album="Release", release_type="single"),
                         "Artist/single/Titel.mp3")
        self.assertEqual(self.path(title="Titel", artist="Artist"), "Artist/single/Titel.mp3")

    def test_missing_artist_or_title_has_no_destination(self):
        for fields in ({"artist": "Artist"}, {"title": "Title"}, {}):
            with self.assertRaises(ScriptError):
                self.path(**fields)
        self.assertFalse(self.output.exists())

    def test_three_digit_tracks_and_windows_names(self):
        self.assertEqual(self.path(title="A/B?", artist="CON", track=123), "_CON/single/123- A_B_.mp3")
        self.assertEqual(component(".."), "_")

    def test_collision_is_shown_before_confirmation(self):
        first = target_path(self.output, self.audio, Metadata(title="Titel", artist="Artist"))
        first.parent.mkdir(parents=True)
        first.write_bytes(b"existing")
        second = target_path(self.output, self.audio, Metadata(title="Titel", artist="Artist"))
        self.assertEqual(second.name, "Titel (2).mp3")


class FileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("ffmpeg"):
            raise unittest.SkipTest("FFmpeg fehlt")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.audio = self.root / "source.mp3"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=1", "-q:a", "0", str(self.audio)], check=True)
        tags = ID3(self.audio)
        tags.add(COMM(encoding=3, lang="eng", desc="note", text=["keep me"]))
        tags.add(TALB(encoding=3, text=["stale album"]))
        tags.add(TXXX(encoding=3, desc="MusicBrainz Track Id", text=["retained-user-identifier"]))
        tags.add(APIC(mime="image/png", type=3, desc="existing cover", data=b"existing image bytes"))
        tags.save(self.audio)
        self.original = self.audio.read_bytes()
        self.target = self.root / "Music" / "Song.mp3"

    def test_real_tags_preserve_unmanaged_comment_identifiers_and_art(self):
        save_confirmed(self.audio, self.target, Metadata(title="Song", artist="Artist", track=3, track_count=12))
        tags = ID3(self.target)
        self.assertEqual(str(tags["TIT2"]), "Song")
        self.assertEqual(str(tags["TRCK"]), "3/12")
        self.assertFalse(tags.getall("TALB"))
        self.assertEqual(tags.getall("COMM")[0].text, ["keep me"])
        self.assertEqual(tags["TXXX:MusicBrainz Track Id"].text, ["retained-user-identifier"])
        self.assertEqual(tags.getall("APIC")[0].data, b"existing image bytes")
        self.assertFalse(self.audio.exists())

    def test_incomplete_metadata_cannot_create_any_destination(self):
        with self.assertRaises(ScriptError):
            save_confirmed(self.audio, self.target, Metadata())
        self.assertEqual(self.audio.read_bytes(), self.original)
        self.assertFalse(self.target.parent.exists())

    def test_collision_after_confirmation_does_not_overwrite_or_lose_source(self):
        self.target.parent.mkdir()
        self.target.write_bytes(b"someone else")
        with self.assertRaises(FileExistsError):
            save_confirmed(self.audio, self.target, Metadata(title="Song", artist="Artist"))
        self.assertEqual(self.audio.read_bytes(), self.original)
        self.assertEqual(self.target.read_bytes(), b"someone else")
        self.assertFalse(list(self.target.parent.glob(".songdl-*")))

    def test_tag_failure_keeps_original_and_cleans_working_copy(self):
        with patch("songdownloader.library.write_tags", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                save_confirmed(self.audio, self.target, Metadata(title="Song", artist="Artist"))
        self.assertEqual(self.audio.read_bytes(), self.original)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.target.parent.glob(".songdl-*")))

    def test_cli_confirmation_writes_real_mp3_at_displayed_path(self):
        cfg = {"output": self.root / "Music", "downloads": self.root, "tools": {}}
        metadata = Metadata(title="Titel", artist="Artist", albumartist="Album Artist", album="Album", track=3)
        with patch("songdownloader.cli.load_settings", return_value=cfg), \
             patch("songdownloader.cli.find_tool", side_effect=lambda name, value: name), \
             patch("songdownloader.cli.download", return_value=self.audio), \
             patch("songdownloader.recognition.identify", return_value=shazam(metadata)), \
             patch("songdownloader.metadata.itunes_proposals", return_value=SourceResult("iTunes", "no_match", "controlled")), \
             patch("songdownloader.cli.interactive_terminal", return_value=True), \
             patch("builtins.input", return_value="j"), \
             redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["https://youtu.be/jNQXAC9IVRw"]), 0)
        target = cfg["output"] / "Album Artist" / "Album" / "03- Titel.mp3"
        self.assertIn(str(target.resolve()), out.getvalue().replace("\n", ""))
        self.assertEqual(str(ID3(target)["TIT2"]), "Titel")
        self.assertFalse(self.audio.exists())


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.audio = self.root / "source.mp3"
        self.audio.write_bytes(b"unchanged")
        self.cfg = {"output": self.root / "Music", "downloads": self.root, "tools": {"obsolete-tool": "unused"}}

    def invoke(self, answer="j", metadata=None, recognition_error=None, interactive=True, download_error=None):
        out, err = io.StringIO(), io.StringIO()
        proposal = metadata if metadata is not None else Metadata(title="Song", artist="Artist")
        with patch("songdownloader.cli.load_settings", return_value=self.cfg), \
             patch("songdownloader.cli.find_tool", side_effect=lambda name, value: name), \
             patch("songdownloader.cli.download", return_value=self.audio, side_effect=download_error) as dl, \
             patch("songdownloader.recognition.identify", return_value=shazam(proposal), side_effect=recognition_error), \
             patch("songdownloader.metadata.itunes_proposals", return_value=SourceResult("iTunes", "no_match", "controlled")), \
             patch("songdownloader.library.save_confirmed", return_value=self.root / "result.mp3") as save, \
             patch("songdownloader.cli.interactive_terminal", return_value=interactive), \
             patch("builtins.input", side_effect=answer if isinstance(answer, BaseException) else [answer]), \
             redirect_stdout(out), redirect_stderr(err):
            code = main(["https://youtu.be/jNQXAC9IVRw"])
        return code, out.getvalue(), err.getvalue(), dl, save

    def test_success_needs_confirmation_and_previews_exact_target(self):
        code, out, err, dl, save = self.invoke()
        self.assertEqual(code, 0)
        self.assertIn(str(self.root.resolve() / "Music" / "Artist" / "single" / "Song.mp3"), out.replace("\n", ""))
        save.assert_called_once()
        self.assertEqual(set(self.cfg["tools"]), {"yt-dlp", "ffmpeg", "deno"})

    def test_rejection_empty_input_and_eof_never_write(self):
        for answer in ("n", "", EOFError()):
            with self.subTest(answer=answer):
                code, out, err, dl, save = self.invoke(answer)
                self.assertEqual(code, 1)
                save.assert_not_called()
                self.assertEqual(self.audio.read_bytes(), b"unchanged")

    def test_noninteractive_call_never_downloads_or_writes(self):
        code, out, err, dl, save = self.invoke(interactive=False)
        self.assertEqual(code, 1)
        dl.assert_not_called()
        save.assert_not_called()

    def test_abort_keeps_file(self):
        code, out, err, dl, save = self.invoke(KeyboardInterrupt())
        self.assertEqual(code, 130)
        self.assertIn(str(self.audio), err)
        save.assert_not_called()

    def test_no_identity_retains_download_even_with_yes_input(self):
        code, out, err, dl, save = self.invoke("j", Metadata(notes=["Kein Treffer"]))
        self.assertEqual(code, 1)
        self.assertNotIn("inWork", out)
        save.assert_not_called()

    def test_network_failure_is_visible_and_can_be_rejected(self):
        code, out, err, dl, save = self.invoke("n", recognition_error=ScriptError("HTTP 429"))
        self.assertIn("HTTP 429", out)
        save.assert_not_called()

    def test_download_failure_does_not_propose_or_save(self):
        code, out, err, dl, save = self.invoke(download_error=ScriptError("Video privat"))
        self.assertEqual(code, 1)
        self.assertIn("Video privat", err)
        save.assert_not_called()

    def test_unknown_input_repeats_question(self):
        with patch("builtins.input", side_effect=["maybe", "J"]), redirect_stdout(io.StringIO()):
            choice = Candidate("s", Metadata(title="Song", artist="Artist"), "controlled", target=self.root / "Song.mp3")
            self.assertEqual(select((choice,), "s")[0], choice)


if __name__ == "__main__":
    unittest.main()
