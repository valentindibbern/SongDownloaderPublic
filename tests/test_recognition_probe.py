"""Probe boundaries with controlled replies and actual retained file bytes."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from mutagen import MutagenError

from songdownloader.models import Candidate, Metadata, SourceResult
from songdownloader.tools import ScriptError
from tests.recognition_probe import probe


class RecognitionProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.files = []
        for index in range(4):
            path = self.root / f"fixture-{index}.mp3"
            path.write_bytes(b"retained fixture " + bytes([index]))
            self.files.append(path)
        self.reader = patch("tests.recognition_probe.MP3", return_value=Mock(info=Mock(length=180)))
        self.reader.start()
        self.addCleanup(self.reader.stop)

    def test_rate_limit_stops_entire_batch_without_release_or_retry(self):
        result = SourceResult("Shazam", "technical_failure", "HTTP 429")
        with patch("tests.recognition_probe.identify", return_value=result) as recognize, \
                patch("tests.recognition_probe.itunes_proposals") as release:
            report = probe(self.files, "ffmpeg")
        self.assertEqual(recognize.call_count, 1)
        release.assert_not_called()
        self.assertEqual(report["unattempted"], 3)
        self.assertTrue(report["files"][0]["source_unchanged"])
        self.assertIn("429", report["files"][0]["recognition"]["detail"])

    def test_conflict_no_match_and_deferral_never_query_release(self):
        candidate = Candidate("s1", Metadata(title="Uncertain", artist="Artist"), "one excerpt", False)
        replies = (SourceResult("Shazam", "conflict", "conflict", (candidate,)),
                   SourceResult("Shazam", "no_match", "no match"), SourceResult("Shazam", "deferred", "long set"))
        with patch("tests.recognition_probe.identify", side_effect=replies) as recognize, \
                patch("tests.recognition_probe.itunes_proposals") as release:
            report = probe(self.files[:3], "ffmpeg")
        self.assertEqual(recognize.call_count, 3)
        release.assert_not_called()
        self.assertEqual(report["stopped_reason"], "")
        self.assertTrue(all(row["source_unchanged"] for row in report["files"]))

    def test_stable_identity_and_one_release_are_recorded_without_writing(self):
        identity = Metadata(title="Song", artist="Artist", shazam_id="123", apple_id="456")
        record = Metadata(title="Song", artist="Artist", album="Album", date="2020", track=2, source="iTunes")
        shazam = SourceResult("Shazam", "results", "2/3", (Candidate("s", identity, "2/3", True),))
        itunes = SourceResult("iTunes", "results", "one release", (Candidate("i", record, "one release", True),))
        before = self.files[0].read_bytes()
        with patch("tests.recognition_probe.identify", return_value=shazam), \
                patch("tests.recognition_probe.itunes_proposals", return_value=itunes) as release:
            report = probe(self.files[:1], "ffmpeg")
        release.assert_called_once_with(identity, {"duration": 180})
        self.assertEqual(self.files[0].read_bytes(), before)
        self.assertEqual(report["files"][0]["release"]["candidates"][0]["metadata"]["album"], "Album")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [f"fixture-{i}.mp3" for i in range(4)])

    def test_failed_file_or_interruption_stops_and_checks_retained_bytes(self):
        for failure, reason in ((ScriptError("HTTP 429"), "probe_error"), (KeyboardInterrupt(), "interrupted")):
            with self.subTest(failure=failure), patch("tests.recognition_probe.identify", side_effect=failure):
                report = probe(self.files, "ffmpeg")
                self.assertEqual(report["stopped_reason"], reason)
                self.assertEqual(report["unattempted"], 3)
                self.assertTrue(report["files"][0]["source_unchanged"])

    def test_changed_source_is_reported_and_later_files_not_requested(self):
        def changed(path, ffmpeg):
            path.write_bytes(b"external concurrent change")
            return SourceResult("Shazam", "no_match", "controlled")
        with patch("tests.recognition_probe.identify", side_effect=changed) as recognize:
            report = probe(self.files, "ffmpeg")
        self.assertEqual(recognize.call_count, 1)
        self.assertFalse(report["files"][0]["source_unchanged"])
        self.assertEqual(report["stopped_reason"], "source_changed_or_unavailable")

    def test_all_inputs_are_checked_before_any_requests(self):
        for paths in ([], self.files * 2, self.files[:1] * 2, [self.root / "missing.mp3"]):
            with self.subTest(paths=paths), patch("tests.recognition_probe.identify") as recognize:
                self.assertRaises(ValueError, probe, paths, "ffmpeg")
                recognize.assert_not_called()

    def test_corrupt_audio_reports_retention_without_requesting_a_service(self):
        original = self.files[0].read_bytes()
        with patch("tests.recognition_probe.MP3", side_effect=MutagenError("invalid MP3")), \
                patch("tests.recognition_probe.identify") as recognize:
            report = probe(self.files, "ffmpeg")
        recognize.assert_not_called()
        self.assertEqual(report["stopped_reason"], "probe_error")
        self.assertTrue(report["files"][0]["source_unchanged"])
        self.assertEqual(self.files[0].read_bytes(), original)

    def test_release_failure_keeps_audio_identity_and_stops_later_files(self):
        metadata = Metadata(title="Song", artist="Artist")
        shazam = SourceResult("Shazam", "results", "2/3", (Candidate("s", metadata, "2/3", True),))
        failed = SourceResult("iTunes", "technical_failure", "HTTP 503")
        with patch("tests.recognition_probe.identify", return_value=shazam) as recognize, \
                patch("tests.recognition_probe.itunes_proposals", return_value=failed):
            report = probe(self.files, "ffmpeg")
        self.assertEqual(recognize.call_count, 1)
        self.assertEqual(report["files"][0]["recognition"]["candidates"][0]["metadata"]["title"], "Song")
        self.assertEqual(report["stopped_reason"], "release_technical_failure")
        self.assertTrue(report["files"][0]["source_unchanged"])
