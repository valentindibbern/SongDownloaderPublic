"""Offline source selection and real temporary-file acceptance."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from dataclasses import FrozenInstanceError
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from mutagen.id3 import COMM, ID3, TALB

from songdownloader.cli import main
from songdownloader.config import load_settings
from songdownloader.diagnostics import Diagnostics
from songdownloader.metadata import Candidate, Metadata, SourceResult, itunes_proposals, youtube_proposal
from songdownloader.recognition import SampleResponses, identify, proposal
from songdownloader.selection import columns, prepare_choices, preview, select
from songdownloader.tools import ScriptError, run


def answer(key="1", title="Song"):
    return {"matches": [{"id": key}], "track": {"key": key, "title": title, "subtitle": "Artist"}}


def record(**values):
    return {"kind": "song", "trackName": "Song", "artistName": "Artist", "trackId": 1,
            "collectionId": 2, "collectionName": "Album", "collectionArtistName": "Album Artist",
            "trackNumber": 3, "trackCount": 12, "discNumber": 1, "discCount": 1,
            "trackTimeMillis": 180000, "releaseDate": "2020-01-02T00:00:00Z", **values}


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.audio = self.root / "downloads" / "source.mp3"

    def choices(self, *sources):
        return prepare_choices(sources, self.root, self.audio)

    def test_conflicts_preserve_positions_keys_and_have_no_recommendation(self):
        source = proposal([answer(), answer("2", "Other"), answer()], 180, [18, 81, 135])
        choices, main_key, _ = self.choices(source)
        self.assertEqual([c.key for c in choices], ["s1", "s2"])
        self.assertEqual([c.metadata.title for c in choices], ["Song", "Other"])
        self.assertIn("2/3", choices[0].evidence)
        self.assertIn("135.0 s", choices[0].evidence)
        self.assertTrue(all(c.selectable for c in choices))
        self.assertIsNone(main_key)
        with self.assertRaises(FrozenInstanceError):
            choices[0].metadata.title = "hidden change"
        with patch("builtins.input", side_effect=["y", "s", "w", " S2 "]), redirect_stdout(io.StringIO()):
            self.assertEqual(select(choices, main_key)[0], choices[1])

    def test_partial_failure_and_bad_sample_preserve_received_identity(self):
        responses = SampleResponses((answer(),), "Shazam HTTP 429")
        with patch("songdownloader.recognition.MP3", return_value=Mock(info=Mock(length=180))), \
             patch("songdownloader.recognition.extract_sample"), \
             patch("songdownloader.recognition.recognize_samples", new=AsyncMock(return_value=responses)):
            result = identify(self.audio, "ffmpeg")
        choices, main_key, _ = self.choices(result)
        self.assertEqual(result.status, "technical_failure")
        self.assertTrue(choices[0].selectable)
        self.assertIsNone(main_key)
        invalid = proposal([answer(), {}], 180)
        self.assertEqual(invalid.candidates[0].metadata.title, "Song")
        self.assertEqual(invalid.status, "technical_failure")
        self.assertFalse(invalid.candidates[0].eligible)

    def test_youtube_only_uses_structured_fields(self):
        context = {"title": "Frank Flektor - Novenbalt", "channel": "Uploader", "upload_date": "20260101"}
        source = youtube_proposal(context)
        self.assertFalse(source.candidates[0].metadata.identified)
        self.assertEqual(source.candidates[0].metadata.date, "")
        choices, main_key, _ = self.choices(source)
        with patch("builtins.input") as prompt:
            self.assertEqual(select(choices, main_key)[1], "no_usable_proposal")
        prompt.assert_not_called()
        source = youtube_proposal({**context, "track": "Song", "artist": "Artist", "album": "Album"})
        self.assertEqual(self.choices(source)[1], "yt")

    def test_catalogue_fallback_is_bounded_and_does_not_parse_video_title(self):
        records = [record(trackId=i + 1) for i in range(30)]
        with patch("songdownloader.metadata.query_itunes", return_value=records) as query:
            result = itunes_proposals(None, {"title": "Frank Flektor - Novenbalt"})
        query.assert_called_once()
        self.assertEqual(query.call_args.args[1]["term"], "Frank Flektor - Novenbalt")
        self.assertEqual(query.call_args.args[1]["limit"], 25)
        self.assertEqual(len(result.candidates), 25)
        self.assertFalse(any(c.eligible for c in result.candidates))
        choices, main_key, _ = self.choices(result)
        with patch("builtins.input", side_effect=["i", "y", "i25"]), redirect_stdout(io.StringIO()):
            self.assertEqual(select(choices, main_key)[0].metadata.apple_id, "25")

    def test_catalogue_releases_stay_separate_and_shazam_is_not_enriched(self):
        source = proposal([answer(), answer()], 180)
        basis = source.candidates[0].metadata
        with patch("songdownloader.metadata.query_itunes", return_value=[record(), record(), record(collectionId=3, collectionName="Other Album")]) as query:
            catalogue = itunes_proposals(basis, {})
        query.assert_called_once()  # no collection fan-out across matching releases
        self.assertEqual([c.key for c in catalogue.candidates], ["i1", "i2"])
        self.assertEqual(basis.album, "")
        self.assertEqual(self.choices(source, catalogue)[1], "s")
        self.assertNotEqual(catalogue.candidates[0].metadata.album, catalogue.candidates[1].metadata.album)

    def test_unique_matching_release_and_albumartist_lookup(self):
        source = proposal([answer(), answer()], 180)
        albums = [{"wrapperType": "collection", "collectionId": 2, "artistName": "Various Artists"}]
        with patch("songdownloader.metadata.query_itunes", side_effect=[[record(collectionArtistName="")], albums]) as query:
            catalogue = itunes_proposals(source.candidates[0].metadata, {})
        self.assertEqual(query.call_count, 2)
        self.assertEqual(catalogue.candidates[0].metadata.albumartist, "Various Artists")
        self.assertEqual(self.choices(source, catalogue)[1], "i")
        with patch("songdownloader.metadata.query_itunes", return_value=[record()]):
            catalogue = itunes_proposals(None, {"track": "Song", "artist": "Artist", "duration": 180})
        self.assertEqual(self.choices(catalogue)[1], "i")
        self.assertIn("keine akustische", catalogue.candidates[0].evidence)

    def test_catalogue_version_duration_mismatch_is_manual_only(self):
        with patch("songdownloader.metadata.query_itunes", return_value=[record(trackName="Song Live"), record(trackId=2, trackTimeMillis=90000)]):
            result = itunes_proposals(Metadata(title="Song", artist="Artist", duration=180), {})
        choices, main_key, _ = self.choices(result)
        self.assertTrue(all(c.selectable for c in choices))
        self.assertIsNone(main_key)
        self.assertIn("Version", choices[0].evidence)
        self.assertIn("Laufzeit", choices[1].evidence)

    def test_collection_lookup_cannot_borrow_another_or_ambiguous_albumartist(self):
        basis = Metadata(title="Song", artist="Artist", duration=180)
        for albums in (
            [{"wrapperType": "collection", "collectionId": 99, "artistName": "Wrong Artist"}],
            [{"wrapperType": "collection", "collectionId": 2, "artistName": name}
             for name in ("Artist A", "Artist B")],
        ):
            with self.subTest(albums=albums), patch("songdownloader.metadata.query_itunes", side_effect=[
                [record(collectionArtistName="")], albums,
            ]) as query:
                catalogue = itunes_proposals(basis, {})
            self.assertEqual(query.call_count, 2)
            candidate = catalogue.candidates[0]
            self.assertEqual(candidate.metadata.albumartist, "")
            self.assertEqual(candidate.metadata.album, "Album")
            self.assertEqual(candidate.metadata.track, 3)
            self.assertNotIn(("albumartist", "iTunes collection"), candidate.provenance)

    def test_catalogue_invalid_optional_fields_do_not_invent_tags(self):
        with patch("songdownloader.metadata.query_itunes", return_value=[record(
            trackNumber=True, trackCount=-1, discNumber="2", discCount=0,
            releaseDate=None, collectionName=None,
        )]):
            catalogue = itunes_proposals(Metadata(title="Song", artist="Artist"), {})
        metadata = catalogue.candidates[0].metadata
        self.assertEqual((metadata.track, metadata.track_count, metadata.disc, metadata.disc_count),
                         (None, None, None, None))
        self.assertEqual((metadata.date, metadata.album), ("", ""))
        self.assertEqual(self.choices(catalogue)[0][0].target, self.root / "Album Artist" / "single" / "Song.mp3")

    def test_source_failures_and_unusable_records_are_distinct(self):
        with patch("songdownloader.metadata.query_itunes") as query:
            self.assertEqual(itunes_proposals(None, {}).status, "not_queried")
        query.assert_not_called()
        with patch("songdownloader.metadata.query_itunes", side_effect=OSError("offline")):
            self.assertEqual(itunes_proposals(None, {"title": "Video"}).status, "technical_failure")
        with patch("songdownloader.metadata.query_itunes", return_value=[None, record(kind="music-video"), record(trackId=None)]):
            result = itunes_proposals(None, {"title": "Video"})
        self.assertEqual(result.status, "no_match")
        self.assertEqual(result.candidates, ())

    def test_apple_lookup_and_invalid_record_do_not_hide_valid_alternative(self):
        with patch("songdownloader.metadata.query_itunes", return_value=[None, record()]) as query:
            result = itunes_proposals(Metadata(title="Song", artist="Artist", apple_id="123"), {})
        self.assertEqual(query.call_args.args[0], "lookup")
        self.assertEqual(query.call_args.args[1]["id"], "123")
        self.assertEqual(len(result.candidates), 1)
        self.assertTrue(result.candidates[0].eligible)

    def test_incomplete_source_key_cannot_approve_another_available_choice(self):
        shazam = proposal([answer(), answer()], 180)
        youtube = youtube_proposal({"title": "context"})
        choices, main_key, _ = self.choices(shazam, youtube)
        with patch("builtins.input", side_effect=["yt", "n"]), redirect_stdout(io.StringIO()):
            selected, decision = select(choices, main_key)
        self.assertIsNone(selected)
        self.assertEqual(decision, "rejected")

    def test_partial_conflict_cannot_recommend_youtube(self):
        conflict = proposal([answer(), answer("2")], 180, failure="HTTP 429")
        youtube = youtube_proposal({"track": "Song", "artist": "Artist"})
        self.assertIsNone(self.choices(conflict, youtube)[1])

    def test_tables_are_static_complete_and_keys_survive_width_changes(self):
        source = proposal([answer(title="音楽 e\u0301 " + "LongTitle" * 10), answer("2")], 180)
        choices, main_key, reason = self.choices(source)
        for width in (20, 60, 80, 120):
            out = io.StringIO()
            with patch("songdownloader.selection.terminal_width", return_value=width):
                preview(self.audio, choices, main_key, reason, (source,), {"title": "Video"}, stream=out)
            value = out.getvalue()
            self.assertNotIn("\r", value)
            self.assertEqual(value.count("Songvorschläge"), 1)
            self.assertEqual(value.count("[s1] Ziel:"), 1)
            self.assertIn(str(choices[0].target), value.replace("\n", ""))
            for line in value.splitlines():
                if line.startswith(("|", "+")):
                    self.assertLessEqual(columns(line), width)


class ConfigTests(unittest.TestCase):
    def test_defaults_explicit_legacy_and_foreign_cwd_preserve_existing_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / "songdl.local.json"
            music = root / "Music"
            for name in ("downloads", "SongDownloader Downloads", "inWork"):
                folder = music / name
                folder.mkdir(parents=True)
                (folder / "old.mp3").write_bytes(name.encode())
            before = {p: p.read_bytes() for p in music.rglob("*.mp3")}
            previous = Path.cwd()
            try:
                os.chdir(music)
                with patch("songdownloader.config.music_folder", return_value=music):
                    for values in ({}, {"output": "Music", "downloads": ""}):
                        config.write_text(json.dumps(values), encoding="utf-8")
                        original = config.read_bytes()
                        cfg = load_settings(config)
                        self.assertEqual(cfg["downloads"], music / "downloads")
                        self.assertEqual(config.read_bytes(), original)
                    for path in ("Music/SongDownloader Downloads", "custom", str(music / "inWork")):
                        config.write_text(json.dumps({"downloads": path}), encoding="utf-8")
                        self.assertEqual(load_settings(config)["downloads"], (root / path).resolve())
            finally:
                os.chdir(previous)
            self.assertEqual({p: p.read_bytes() for p in music.rglob("*.mp3")}, before)


class FilingAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("ffmpeg"):
            raise unittest.SkipTest("FFmpeg required for synthetic MP3 acceptance")
        cls.fixture = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.fixture.cleanup)
        audio = Path(cls.fixture.name) / "fixture.mp3"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=3", "-q:a", "0", str(audio)], check=True)
        tags = ID3(audio)
        tags.add(COMM(encoding=3, lang="eng", desc="note", text="preserve"))
        tags.add(TALB(encoding=3, text="old album"))
        tags.save(audio)
        cls.original = audio.read_bytes()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.audio = self.root / "downloads" / "Original.mp3"
        self.audio.parent.mkdir()
        self.audio.write_bytes(self.original)
        self.output = self.root / "Music"
        self.conflict = proposal([answer(), answer("2", "Other"), answer()], 180, [18, 81, 135])

    def invoke(self, answers, shazam=None, video=None, records=None, debug=False, patches=None):
        def download(url, cfg, info, **kwargs):
            info.update(video or {"title": "Unparsed video title", "channel": "Uploader"})
            return self.audio
        out, err = io.StringIO(), io.StringIO()
        defaults = {
            "songdownloader.cli.load_settings": Mock(return_value={"output": self.output, "downloads": self.audio.parent, "tools": {}}),
            "songdownloader.cli.find_tool": Mock(side_effect=lambda name, value: name),
            "songdownloader.cli.download": Mock(side_effect=download),
            "songdownloader.cli.interactive_terminal": Mock(return_value=True),
            "songdownloader.recognition.identify": Mock(return_value=shazam or self.conflict),
            "songdownloader.metadata.query_itunes": Mock(return_value=records or []),
            "builtins.input": Mock(side_effect=answers),
        }
        defaults.update(patches or {})
        with ExitStack() as stack:
            for target, replacement in defaults.items():
                stack.enter_context(patch(target, replacement))
            if debug:
                diag = Diagnostics(self.root / "logs")
                stack.enter_context(patch("songdownloader.cli.Diagnostics", return_value=diag))
                stack.enter_context(patch.object(diag, "tool_versions"))
            stack.enter_context(redirect_stdout(out))
            stack.enter_context(redirect_stderr(err))
            code = main((["-d"] if debug else []) + ["https://youtu.be/LE4YN_E0mE4"])
        return code, out.getvalue(), err.getvalue(), defaults

    def test_choose_uncertain_second_identity_files_exact_preview_and_logs_choice(self):
        # Pre-existing target forces a suffix before consent.
        first = self.output / "Artist" / "single" / "Other.mp3"
        first.parent.mkdir(parents=True)
        first.write_bytes(b"existing")
        code, out, err, calls = self.invoke(["y", "w", "s", "s2"], debug=True)
        target = first.with_name("Other (2).mp3")
        self.assertEqual(code, 0, err)
        self.assertIn(str(target), out.replace("\n", ""))
        tags = ID3(target)
        self.assertEqual(str(tags["TIT2"]), "Other")
        self.assertFalse(tags.getall("TALB"))
        self.assertTrue(tags.getall("COMM"))
        self.assertFalse(self.audio.exists())
        self.assertEqual(first.read_bytes(), b"existing")
        self.assertFalse((self.output / "inWork").exists())
        self.assertEqual(calls["songdownloader.metadata.query_itunes"].call_count, 1)
        logs = "\n".join(p.read_text(encoding="utf-8") for p in (self.root / "logs").rglob("*.jsonl"))
        self.assertIn('"candidate_id": "s2"', logs)
        self.assertIn('"decision": "confirmed"', logs)
        self.assertNotIn("unchanged_inwork", logs)

    def test_catalogue_alternative_survives_shazam_failure(self):
        failure = SourceResult("Shazam", "technical_failure", "HTTP 429")
        code, out, err, _ = self.invoke(["i"], shazam=failure, records=[record()])
        target = self.output / "Album Artist" / "Album" / "03- Song.mp3"
        self.assertEqual(code, 0, err)
        self.assertIn("HTTP 429", out)
        self.assertIn(str(target), out.replace("\n", ""))
        self.assertEqual(str(ID3(target)["TALB"]), "Album")

    def test_structured_youtube_survives_all_service_failures(self):
        failure = SourceResult("Shazam", "technical_failure", "timeout")
        code, out, err, _ = self.invoke(["yt"], shazam=failure,
            video={"title": "context", "track": "Track", "artist": "Artist"},
            patches={"songdownloader.metadata.query_itunes": Mock(side_effect=OSError("catalogue offline"))})
        self.assertEqual(code, 0, err)
        self.assertIn("catalogue offline", out)
        self.assertEqual(str(ID3(self.output / "Artist" / "single" / "Track.mp3")["TIT2"]), "Track")

    def test_rejection_eof_interrupt_and_removed_key_preserve_source(self):
        for answers, expected in ((["n"], 1), ([""], 1), ([EOFError()], 1),
                                  ([KeyboardInterrupt()], 130), (["w", "y", "n"], 1)):
            with self.subTest(answers=answers):
                code, out, err, _ = self.invoke(answers)
                self.assertEqual(code, expected)
                self.assertEqual(self.audio.read_bytes(), self.original)
                self.assertFalse(self.output.exists())
                self.assertNotIn("[1/3]", out)
                self.assertNotIn("Fertig:", out)
        self.assertFalse((self.root / "logs").exists())

    def test_all_sources_fail_or_are_incomplete_never_prompt_or_create_folders(self):
        for source in (SourceResult("Shazam", "technical_failure", "HTTP 429"),
                       proposal([{"matches": []}], 180)):
            code, out, err, calls = self.invoke(["j"], shazam=source)
            self.assertEqual(code, 1)
            calls["builtins.input"].assert_not_called()
            self.assertEqual(self.audio.read_bytes(), self.original)
            self.assertFalse(self.output.exists())
            # The terminal may wrap the source path, including within the extension.
            self.assertIn(f"Quelle: {self.audio}", out.replace("\n", ""))

    def test_late_collision_tag_and_publication_failures_preserve_original(self):
        target = self.output / "Artist" / "single" / "Other.mp3"
        def collide(question):
            target.parent.mkdir(parents=True)
            target.write_bytes(b"late collision")
            return "s2"
        code, out, err, _ = self.invoke(collide)
        self.assertEqual(code, 1)
        self.assertEqual(target.read_bytes(), b"late collision")
        self.assertEqual(self.audio.read_bytes(), self.original)
        target.unlink()
        for operation in ("songdownloader.library.write_tags", "songdownloader.library.os." + ("rename" if os.name == "nt" else "link")):
            with self.subTest(operation=operation):
                code, out, err, _ = self.invoke(["s2"], patches={operation: Mock(side_effect=OSError("controlled full"))})
                self.assertEqual(code, 1)
                self.assertIn("controlled full", err)
                self.assertEqual(self.audio.read_bytes(), self.original)
                self.assertFalse(target.exists())
                self.assertFalse(list(self.output.rglob(".songdl-*")))

    def test_source_removal_failure_reports_both_actual_files_and_failure(self):
        original_unlink = Path.unlink
        def unlink(path, *args, **kwargs):
            if path == self.audio:
                raise PermissionError("source locked")
            return original_unlink(path, *args, **kwargs)
        with patch.object(Path, "unlink", unlink):
            code, out, err, _ = self.invoke(["s2"])
        target = self.output / "Artist" / "single" / "Other.mp3"
        self.assertEqual(code, 1)
        self.assertIn("Teilweise abgeschlossen", err)
        self.assertIn(str(target), err)
        self.assertIn(str(self.audio), err)
        self.assertEqual(self.audio.read_bytes(), self.original)
        self.assertEqual(str(ID3(target)["TIT2"]), "Other")

    def test_interrupt_during_tagging_keeps_source_and_cleans_copy(self):
        code, out, err, _ = self.invoke(["s2"], patches={"songdownloader.library.write_tags": Mock(side_effect=KeyboardInterrupt())})
        self.assertEqual(code, 130)
        self.assertEqual(self.audio.read_bytes(), self.original)
        self.assertFalse(list(self.output.rglob("*.mp3")))

    def test_interrupt_after_publication_reports_partial_completion(self):
        original_unlink = Path.unlink
        def unlink(path, *args, **kwargs):
            if path == self.audio:
                raise KeyboardInterrupt()
            return original_unlink(path, *args, **kwargs)
        with patch.object(Path, "unlink", unlink):
            code, out, err, _ = self.invoke(["s2"])
        target = self.output / "Artist" / "single" / "Other.mp3"
        self.assertEqual(code, 130)
        self.assertIn("Teilweise abgeschlossen", err)
        self.assertIn(str(target), err)
        self.assertEqual(self.audio.read_bytes(), self.original)
        self.assertEqual(str(ID3(target)["TIT2"]), "Other")


class QuietToolTests(unittest.TestCase):
    def test_normal_progress_hides_tool_chatter_but_keeps_warnings(self):
        from songdownloader.progress import DownloadProgress, PREFIX
        stream = io.StringIO()
        progress = DownloadProgress(stream, interactive=False, messages=False)
        progress.line("[ExtractAudio] Destination: source.mp3\n")
        progress.line("WARNING: codec warning\n")
        progress.line(PREFIX + json.dumps({"status": "finished", "downloaded": 100}) + "\n")
        progress.close()
        self.assertNotIn("ExtractAudio", stream.getvalue())
        self.assertIn("codec warning", stream.getvalue())
        self.assertEqual(stream.getvalue().count("Download abgeschlossen"), 1)

    def test_quiet_failure_keeps_bounded_sanitized_unprefixed_cause(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(ScriptError) as raised:
            run([sys.executable, "-c", "import sys; [print('noise') for _ in range(30)]; print('decoder failed api_key=SECRET'); sys.exit(9)"], quiet=True)
        self.assertEqual(err.getvalue(), "")
        self.assertIn("decoder failed", str(raised.exception))
        self.assertIn("Exitcode 9", str(raised.exception))
        self.assertNotIn("SECRET", str(raised.exception))
        self.assertLessEqual(str(raised.exception).count("noise"), 11)
