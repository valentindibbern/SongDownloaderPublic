"""Local diagnostic contracts, with controlled service responses."""
import asyncio
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from mutagen.id3 import ID3, COMM, TALB
from shazamio.exceptions import RateLimited

from songdownloader.cli import main
from songdownloader.diagnostics import Diagnostics
from songdownloader.library import save_confirmed
from songdownloader.metadata import Candidate, Metadata, SourceResult, itunes_proposals, query_itunes
from songdownloader.recognition import SampleResponses, identify, recognize_samples
from songdownloader.tools import ScriptError, run


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.diag = Diagnostics(self.root / "logs")
        self.addCleanup(self.diag.close)
        self.audio = self.root / "Ä Original.mp3"
        self.audio.write_bytes(b"unchanged")

    def records(self, component="app"):
        path = self.diag.folder / (component + (".jsonl" if component in {"metadata", "recognition"} else ".log"))
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def all_text(self):
        return "\n".join(p.read_text(encoding="utf-8") for p in self.diag.folder.iterdir())

    def invoke(self, arguments=None, answer="n", metadata=None, interactive=True, recognition_error=None, **patches):
        cfg = {"tools": {}, "output": self.root / "Music", "downloads": self.root}
        defaults = {
            "songdownloader.cli.Diagnostics": Mock(return_value=self.diag),
            "songdownloader.cli.load_settings": Mock(return_value=cfg),
            "songdownloader.cli.find_tool": Mock(side_effect=lambda name, value: name),
            "songdownloader.cli.download": Mock(return_value=self.audio),
            "songdownloader.recognition.identify": Mock(return_value=SourceResult("Shazam", "results", "controlled", (Candidate("s", metadata or Metadata(), "controlled", True),)), side_effect=recognition_error),
            "songdownloader.metadata.itunes_proposals": Mock(return_value=SourceResult("iTunes", "no_match", "controlled")),
            "songdownloader.cli.interactive_terminal": Mock(return_value=interactive),
            "builtins.input": Mock(side_effect=[answer]),
        }
        defaults.update(patches)
        with ExitStack() as stack:
            for target, replacement in defaults.items():
                stack.enter_context(patch(target, replacement))
            stack.enter_context(patch.object(self.diag, "tool_versions"))
            stack.enter_context(redirect_stdout(io.StringIO()))
            stack.enter_context(redirect_stderr(io.StringIO()))
            code = main(arguments or ["-d", "https://youtu.be/jNQXAC9IVRw"])
        return code, defaults

    def test_unique_lazy_files_and_structured_envelopes(self):
        other = Diagnostics(self.root / "logs")
        self.addCleanup(other.close)
        self.assertNotEqual(self.diag.folder, other.folder)
        self.assertEqual([p.name for p in self.diag.folder.iterdir()], ["app.log"])
        self.diag.event("metadata", "unicode", title="Künstler – Grüße")
        row = self.records("metadata")[0]
        self.assertEqual(row["title"], "Künstler – Grüße")
        self.assertEqual(row["run_id"], self.diag.run_id)
        self.assertRegex(row["time"], r"[+-]\d\d:\d\d$")
        self.assertGreaterEqual(row["elapsed"], 0)

    def test_secrets_are_removed_from_native_output_and_exception_chain(self):
        secrets = ["cookie-SECRET", "bearer-SECRET", "key-SECRET", "sig-SECRET", "audio-SECRET", "url-SECRET", "basic-SECRET"]
        message = ("\x1b[31mCookie: cookie-SECRET\nAuthorization: Bearer bearer-SECRET\n"
                   'api_key="key-SECRET" signature=sig-SECRET '
                   'data:audio/vnd.shazam.sig;base64,audio-SECRET '
                   'https://user:pass@host/media?token=url-SECRET\n'
                   '\'Authorization\': \'Basic basic-SECRET\'')
        self.diag.line(message)
        try:
            try:
                raise ValueError(message)
            except ValueError as exc:
                raise ScriptError("zusammengefasst") from exc
        except ScriptError as exc:
            self.diag.error("app", "error", exc)
        self.diag.event("recognition", "bounded", signature="sig-SECRET", values=list(range(100)), message="x" * 5000)
        text = self.all_text()
        for secret in secrets:
            self.assertNotIn(secret, text)
        self.assertNotIn("\x1b", text)
        self.assertIn("gekürzt", text)
        self.assertIn("ValueError", text)

    def test_write_failure_warns_once_and_keeps_operation_available(self):
        with patch.object(self.diag, "_write", side_effect=OSError("full")), redirect_stderr(io.StringIO()) as err:
            self.diag.event("app", "first")
            self.diag.event("app", "second")
            self.diag.close()
        self.assertTrue(self.diag.failed)
        self.assertEqual(err.getvalue().count("Warnung"), 1)

    def test_initial_disk_failure_and_close_failure(self):
        from songdownloader.diagnostics import file_exists
        with patch.object(Path, "is_file", side_effect=PermissionError("stat denied")):
            self.assertIsNone(file_exists(self.audio))
        blocked = self.root / "file"
        blocked.write_text("occupied", encoding="utf-8")
        with self.assertRaises(OSError):
            Diagnostics(blocked)
        handle = Mock()
        handle.close.side_effect = OSError("close failed")
        with patch.dict(self.diag.handles, {"broken": handle}), redirect_stderr(io.StringIO()) as err:
            self.diag.close()
        self.assertTrue(self.diag.failed)
        self.assertEqual(err.getvalue().count("Warnung"), 1)

    def test_default_log_root_is_independent_of_cwd(self):
        # Resolve the default path while stopping before creating persistent logs.
        captured = []
        def mkdir(path, **kwargs):
            captured.append(path)
            raise PermissionError("controlled stop")
        import os
        previous = Path.cwd()
        try:
            os.chdir(self.root)
            with patch.object(Path, "mkdir", mkdir), self.assertRaises(PermissionError):
                Diagnostics()
        finally:
            os.chdir(previous)
        self.assertEqual(captured[0].parent, Path(__file__).resolve().parents[1] / "logs")

    def test_real_ffmpeg_sample_error_is_captured(self):
        import shutil
        from songdownloader.recognition import extract_sample
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("FFmpeg fehlt")
        with redirect_stderr(io.StringIO()), self.assertRaises(ScriptError):
            extract_sample(self.root / "missing.mp3", self.root / "sample.wav", 0, ffmpeg, diagnostics=self.diag)
        self.assertIn("missing.mp3", self.all_text())
        self.assertNotEqual(self.records()[-1]["exitcode"], 0)

    def test_initial_failure_aborts_before_download(self):
        code, calls = self.invoke(**{"songdownloader.cli.Diagnostics": Mock(side_effect=OSError("denied"))})
        self.assertEqual(code, 1)
        calls["songdownloader.cli.download"].assert_not_called()

    def test_help_version_and_disabled_mode_do_not_start_diagnostics(self):
        for arguments in (["-d", "--help"], ["--debug", "--version"]):
            with self.subTest(arguments=arguments), patch("songdownloader.cli.Diagnostics") as start, redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as exit_:
                    main(arguments)
                self.assertEqual(exit_.exception.code, 0)
                start.assert_not_called()
        code, calls = self.invoke(arguments=["https://youtu.be/jNQXAC9IVRw"])
        calls["songdownloader.cli.Diagnostics"].assert_not_called()
        self.assertEqual(code, 1)

    def test_flags_on_either_side_and_noninteractive_outcome(self):
        for flag in ("-d", "--debug"):
            for arguments in ([flag, "https://youtu.be/jNQXAC9IVRw"], ["https://youtu.be/jNQXAC9IVRw", flag]):
                with self.subTest(arguments=arguments):
                    diag = Diagnostics(self.root / "logs")
                    self.diag = diag
                    self.addCleanup(diag.close)
                    code, calls = self.invoke(arguments, interactive=False)
                    self.assertEqual(code, 1)
                    self.assertEqual(self.records()[-1]["outcome"], "noninteractive")
                    calls["songdownloader.cli.download"].assert_not_called()

    def test_rejection_eof_and_interrupt_never_save(self):
        for answer, decision, code in (("", "rejected", 1), ("n", "rejected", 1),
                                       (EOFError(), "eof", 1), (KeyboardInterrupt(), "interrupted", 130)):
            with self.subTest(decision=decision):
                self.diag = Diagnostics(self.root / "logs")
                self.addCleanup(self.diag.close)
                with patch("songdownloader.library.save_confirmed") as save:
                    result, _ = self.invoke(answer=answer, metadata=Metadata(title="Song", artist="Artist"))
                self.assertEqual(result, code)
                save.assert_not_called()
                self.assertEqual(self.records()[-1]["outcome"], decision)
                self.assertEqual(self.audio.read_bytes(), b"unchanged")
                self.assertIn(decision, [r.get("decision") for r in self.records("metadata")])

    def test_rate_limit_retains_download_and_records_failure(self):
        code, _ = self.invoke(answer="j", recognition_error=ScriptError("HTTP 429"))
        self.assertEqual(code, 1)
        self.assertEqual(self.records()[-1]["outcome"], "no_usable_proposal")
        self.assertEqual(self.audio.read_bytes(), b"unchanged")
        self.assertIn("HTTP 429", self.all_text())
        self.assertFalse((self.root / "Music" / "inWork").exists())

    def test_late_logging_failure_does_not_create_consent(self):
        real_write = self.diag._write
        def fail(component, event, fields):
            if event == "preview":
                raise OSError("full")
            return real_write(component, event, fields)
        with patch.object(self.diag, "_write", side_effect=fail), patch("songdownloader.library.save_confirmed") as save:
            code, _ = self.invoke(answer="n", metadata=Metadata(title="Song", artist="Artist"))
        save.assert_not_called()
        self.assertEqual(code, 1)
        self.assertIn("diagnostics_incomplete", self.all_text())

    def test_real_child_output_and_exitcode_are_recorded(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(ScriptError):
            run([sys.executable, "-c", "import sys; print('api_key=private-SECRET'); sys.exit(7)"], diagnostics=self.diag)
        self.assertNotIn("private-SECRET", self.all_text())
        self.assertEqual(self.records()[-1]["exitcode"], 7)

    def test_real_tag_changes_preserve_unmanaged_frames(self):
        tags = ID3()
        tags.add(TALB(encoding=3, text="old album"))
        tags.add(COMM(encoding=3, lang="eng", desc="secret", text="unmanaged-SECRET"))
        tags.save(self.audio)
        target = self.root / "Music" / "Song.mp3"
        save_confirmed(self.audio, target, Metadata(title="Song", artist="Artist"), diagnostics=self.diag)
        self.assertFalse(ID3(target).getall("TALB"))
        self.assertTrue(ID3(target).getall("COMM"))
        self.assertNotIn("unmanaged-SECRET", self.all_text())
        self.assertTrue(any(r["event"] == "tag_change" and r["field"] == "TALB" and r["action"] == "remove" for r in self.records()))
        self.assertIn("source_removed", self.all_text())

    def test_collision_tag_failure_and_source_removal_failure(self):
        target = self.root / "Music" / "Song.mp3"
        target.parent.mkdir()
        target.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            save_confirmed(self.audio, target, Metadata(title="Song", artist="Artist"), diagnostics=self.diag)
        self.assertEqual(target.read_bytes(), b"existing")
        self.assertTrue(self.records()[-1]["source_exists"])
        target.unlink()
        with patch("songdownloader.library.write_tags", side_effect=OSError("tag full")), self.assertRaises(OSError):
            save_confirmed(self.audio, target, Metadata(title="Song", artist="Artist"), diagnostics=self.diag)
        self.assertFalse(target.exists())
        original_unlink = Path.unlink
        def unlink(path, *args, **kwargs):
            if path == self.audio:
                raise PermissionError("source locked")
            return original_unlink(path, *args, **kwargs)
        with patch.object(Path, "unlink", unlink), self.assertRaises(ScriptError):
            save_confirmed(self.audio, target, Metadata(title="Song", artist="Artist"), diagnostics=self.diag)
        self.assertTrue(target.exists())
        self.assertTrue(self.audio.exists())
        self.assertIn("source_removal_failed", self.all_text())
        self.assertFalse(list(target.parent.glob(".songdl-*")))

    def test_sample_deduplication_and_deferred_reasons(self):
        for duration in (2, 10, 601):
            with patch("songdownloader.recognition.MP3", return_value=Mock(info=Mock(length=duration))), \
                 patch("songdownloader.recognition.extract_sample") as extract, \
                 patch("songdownloader.recognition.recognize_samples", new=AsyncMock(return_value=SampleResponses(({"matches": []},)))) as request:
                identify(self.audio, "ffmpeg", diagnostics=self.diag)
                self.assertEqual(extract.call_count, 1 if duration == 10 else 0)
                self.assertEqual(request.call_count, 1 if duration == 10 else 0)
        rows = self.records("recognition")
        self.assertEqual([r["reason"] for r in rows if r["event"] == "deferred"], ["audio_too_short", "audio_over_ten_minutes"])
        self.assertEqual(len([r for r in rows if r["event"] == "sample"]), 1)

    def test_actual_request_boundary_keeps_earlier_response_on_failure(self):
        client, shazam = Mock(), Mock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        shazam.__aenter__ = AsyncMock(return_value=shazam)
        shazam.__aexit__ = AsyncMock(return_value=False)
        for failure in (RateLimited("limited"), TimeoutError(), ConnectionError("offline")):
            shazam.recognize = AsyncMock(side_effect=[{"matches": []}, failure])
            with patch("songdownloader.recognition.HTTPClient", return_value=client), \
                 patch("songdownloader.recognition.Shazam", return_value=shazam):
                result = asyncio.run(recognize_samples([Path("one"), Path("two"), Path("three")], diagnostics=self.diag))
                self.assertEqual(len(result.answers), 1)
                self.assertTrue(result.failure)
            self.assertEqual(shazam.recognize.await_count, 2)
        rows = self.records("recognition")
        self.assertEqual(len([r for r in rows if r["event"] == "response"]), 3)
        limited = next(r for r in rows if r["event"] == "request_failed" and r["http_status"] == 429)
        self.assertIn("RateLimited", limited["status_source"])
        self.assertIsNone(limited["retry_after"])

    def test_recognition_outcomes_are_distinct(self):
        def answer(key):
            return {"matches": [{"id": key}], "track": {"key": key, "title": "Song", "subtitle": "Artist"}}
        answers = ([{"matches": []}], [answer("1")], [answer("1"), answer("2")],
                   [answer("1"), answer("1")], [{}], [{"matches": None}])
        for records in answers:
            with patch("songdownloader.recognition.MP3", return_value=Mock(info=Mock(length=180))), \
                 patch("songdownloader.recognition.extract_sample"), \
                 patch("songdownloader.recognition.recognize_samples", new=AsyncMock(return_value=SampleResponses(tuple(records)))):
                try:
                    identify(self.audio, "ffmpeg", diagnostics=self.diag)
                except ScriptError:
                    pass
        reasons = [r.get("reason") for r in self.records("recognition")]
        for reason in ("no_match", "conflict", "results", "processing_or_protocol_error"):
            self.assertIn(reason, reasons)

    def test_itunes_reasons_partial_failure_and_candidate_allowlist(self):
        base = {"kind": "song", "trackName": "Song", "artistName": "Artist", "trackId": 1,
                "collectionId": 2, "collectionName": "Album", "trackTimeMillis": 180000,
                "previewUrl": "preview-SECRET", "artworkUrl100": "artwork-SECRET"}
        records = [{**base, "trackName": "Song Live", "trackId": 2}, {**base, "artistName": "Other", "trackId": 3},
                   {**base, "trackTimeMillis": 1000, "trackId": 4}, {**base, "trackId": None}, base]
        with patch("songdownloader.metadata.query_itunes", side_effect=[records, OSError("album offline")]):
            result = itunes_proposals(Metadata(title="Song", artist="Artist", duration=180), {}, diagnostics=self.diag)
        self.assertEqual(len(result.candidates), 4)
        self.assertEqual(result.candidates[-1].metadata.album, "Album")
        reasons = [r.get("reason") for r in self.records("metadata")]
        for reason in ("title_or_version_mismatch", "artist_mismatch", "duration_mismatch", "missing_identifiers", "matching"):
            self.assertIn(reason, reasons)
        self.assertIn("albumartist_failed", self.all_text())
        self.assertNotIn("preview-SECRET", self.all_text())
        self.assertNotIn("artwork-SECRET", self.all_text())
        with patch("songdownloader.metadata.query_itunes", side_effect=OSError("outage")):
            result = itunes_proposals(Metadata(title="Song", artist="Artist"), {}, diagnostics=self.diag)
        self.assertEqual(result.status, "technical_failure")

    def test_itunes_real_query_boundary_logs_status_and_protocol_failure(self):
        response = io.StringIO('{"results": []}')
        response.status = 200
        with patch("songdownloader.metadata.urlopen", return_value=response) as request:
            self.assertEqual(query_itunes("search", {"country": "US", "term": "Artist Song"}, diagnostics=self.diag), [])
        from songdownloader import __version__
        self.assertEqual(request.call_args.args[0].get_header("User-agent"), f"SongDownloader/{__version__}")
        self.assertIn('"status": 200', self.all_text())
        response = io.StringIO('{"results": null}')
        response.status = 200
        with patch("songdownloader.metadata.urlopen", return_value=response), self.assertRaises(ScriptError):
            query_itunes("lookup", {"id": 1}, diagnostics=self.diag)
        self.assertIn("invalid_response", self.all_text())
        self.assertIn("query_failed", self.all_text())


if __name__ == "__main__":
    unittest.main()
