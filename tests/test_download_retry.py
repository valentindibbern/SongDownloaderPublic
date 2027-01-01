"""Exercise byte-range recovery against a local HTTP server and real conversion."""
from contextlib import redirect_stdout
from dataclasses import replace
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from mutagen.mp3 import MP3

from songdownloader.cli import main
from songdownloader.diagnostics import DISABLED
from songdownloader.http_audio import transfer
from songdownloader.media import execute_download, plan_download, show_download
from songdownloader.progress import DownloadProgress
from songdownloader.tools import ScriptError, run
from tests.source_fixtures import checked, YOUTUBE_URL


class RangeFixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        fixture = self.server
        byte_range = self.headers.get("Range")
        fixture.requests.append((byte_range, self.headers.get("If-Range")))
        if not byte_range or fixture.interruption == "repeat":
            status = 206 if byte_range else 200
            offset = int(byte_range.removeprefix("bytes=").rstrip("-")) if byte_range else 0
            self.send_media(status, offset, fixture.payload[offset:], fixture.validator, fixture.modified,
                            advertised=len(fixture.payload) - offset, interrupted=True)
            return

        offset = int(byte_range.removeprefix("bytes=").rstrip("-"))
        status = fixture.resume_status
        if status >= 300:
            self.send_error(status)
            return
        offset = 0 if status == 200 else offset + fixture.wrong_offset
        self.send_media(status, offset, fixture.payload[offset:], fixture.resume_validator, fixture.modified)

    def send_media(self, status, offset, body, validator, modified, *, advertised=None, interrupted=False):
        fixture = self.server
        self.send_response(status)
        self.send_header("Content-Length", str(len(body) if advertised is None else advertised))
        if status == 206:
            total = len(fixture.payload) + fixture.wrong_total
            self.send_header("Content-Range", f"bytes {offset}-{len(fixture.payload) - 1}/{total}")
        if validator:
            self.send_header("ETag", validator)
        if modified:
            self.send_header("Last-Modified", modified)
        self.end_headers()
        if interrupted:
            body = body[:fixture.cut] if not offset else b""
        self.wfile.write(body)
        fixture.sent.append(len(body))
        if status == 206 and not interrupted:
            fixture.completed_range.set()
        if interrupted and fixture.interruption == "stall":
            fixture.stall.wait(3)
        elif interrupted and fixture.interruption == "reset":
            self.wfile.flush()
            # Give the receiver time to take the prefix before closing with RST.
            time.sleep(.08)
            linger = struct.pack("HH" if os.name == "nt" else "ii", 1, 0)
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
            self.connection.close()


class RetryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.stream = io.StringIO()
        self.progress = DownloadProgress(self.stream, interactive=True)
        fixture = ThreadingHTTPServer(("127.0.0.1", 0), RangeFixture)
        self.fixture = fixture
        fixture.payload = bytes(range(256)) * 1000
        fixture.cut = int(len(fixture.payload) * .977)
        fixture.validator = fixture.resume_validator = '"original"'
        fixture.modified = None
        fixture.wrong_offset = fixture.wrong_total = 0
        fixture.resume_status = 206
        fixture.interruption = "eof"
        fixture.stall = threading.Event()
        fixture.completed_range = threading.Event()
        fixture.requests = []
        fixture.sent = []
        thread = threading.Thread(target=fixture.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        thread.start()
        self.addCleanup(self.close_server, thread)
        delays = patch("songdownloader.http_audio.RETRY_DELAYS", (0, 0))
        delays.start()
        self.addCleanup(delays.stop)
        source = checked()
        self.source = replace(source, audio=replace(
            source.audio, ext="webm", format_id="251",
            url=f"http://127.0.0.1:{fixture.server_port}/audio?token=private"
        ))

    def close_server(self, thread):
        self.fixture.stall.set()
        self.fixture.shutdown()
        self.fixture.server_close()
        thread.join(2)

    def test_preview_keeps_retry_notice_in_both_modes_and_lists_only_direct_files(self):
        plan = plan_download(self.source, {"downloads": self.root / "downloads"})
        for verbose in (False, True):
            with self.subTest(verbose=verbose), redirect_stdout(io.StringIO()) as output:
                show_download(plan, verbose=verbose)
                text = output.getvalue()
                self.assertIn("Fortsetzungen im selben Lauf", text)
                self.assertIn(str(plan.stage), text)
                self.assertIn(str(plan.target), text)
                self.assertEqual(plan.partial.name in text, verbose)
                self.assertEqual(("Konvertierung: " + plan.converted.name) in text, verbose)
                for unwanted in ("result.json", "-Frag<N>", "token=private"):
                    self.assertNotIn(unwanted, text)
        self.assertFalse(plan.root.exists())

    def test_read_timeout_resumes_only_the_missing_range(self):
        self.fixture.interruption = "stall"
        partial = self.root / "audio.webm.part"
        with patch("songdownloader.http_audio.SOCKET_TIMEOUT", .25):
            transfer(self.source.audio, partial, self.progress, DISABLED)
        self.assertEqual(partial.read_bytes(), self.fixture.payload)
        self.assertEqual(self.fixture.requests, [(None, None), (f"bytes={self.fixture.cut}-", '"original"')])
        self.assertTrue(self.fixture.completed_range.wait(2), "Server did not record the finished range")
        self.assertEqual(self.fixture.sent, [self.fixture.cut, len(self.fixture.payload) - self.fixture.cut])
        self.assertIn("TimeoutError", self.stream.getvalue())
        self.assertIn("100.0%", self.stream.getvalue())

    def test_last_modified_can_validate_the_same_range(self):
        self.fixture.validator = self.fixture.resume_validator = None
        self.fixture.modified = "Wed, 01 Jan 2020 00:00:00 GMT"
        partial = self.root / "audio.webm.part"
        transfer(self.source.audio, partial, self.progress, DISABLED)
        self.assertEqual(partial.read_bytes(), self.fixture.payload)
        self.assertEqual(self.fixture.requests[-1], (f"bytes={self.fixture.cut}-", self.fixture.modified))

    def test_unsafe_range_response_keeps_the_prefix_and_never_converts(self):
        scenarios = (
            {"resume_status": 200}, {"wrong_offset": 1}, {"wrong_total": 1},
            {"resume_validator": '"different"'}, {"resume_validator": None},
            {"resume_status": 416}, {"resume_status": 403}, {"resume_status": 429},
            {"validator": None}, {"validator": 'W/"original"'},
        )
        for changes in scenarios:
            with self.subTest(changes=changes), patch.multiple(self.fixture, **changes):
                self.fixture.requests.clear()
                plan = plan_download(self.source, {"downloads": self.root})
                with patch("songdownloader.media.run") as convert, redirect_stdout(io.StringIO()):
                    with self.assertRaises(ScriptError) as raised:
                        execute_download(plan, {})
                convert.assert_not_called()
                count = 1 if "validator" in changes else 2
                self.assertEqual(len(self.fixture.requests), count)
                self.assertEqual(plan.partial.read_bytes(), self.fixture.payload[:self.fixture.cut])
                self.assertIn(str(plan.partial), str(raised.exception))
                self.assertNotIn("token=private", str(raised.exception))
                self.assertFalse(plan.target.exists())

    def test_retry_limit_and_cancellation_keep_each_partial(self):
        self.fixture.interruption = "repeat"
        first = self.root / "exhausted.part"
        with self.assertRaisesRegex(ScriptError, "nach 2 Wiederholungen"):
            transfer(self.source.audio, first, self.progress, DISABLED)
        expected = (f"bytes={self.fixture.cut}-", '"original"')
        self.assertEqual(self.fixture.requests, [(None, None), expected, expected])
        self.assertEqual(first.read_bytes(), self.fixture.payload[:self.fixture.cut])

        self.fixture.requests.clear()
        plan = plan_download(self.source, {"downloads": self.root})
        with patch("songdownloader.http_audio.time.sleep", side_effect=KeyboardInterrupt), \
             self.assertRaises(KeyboardInterrupt) as raised, redirect_stdout(io.StringIO()):
            execute_download(plan, {})
        self.assertEqual(self.fixture.requests, [(None, None)])
        self.assertEqual(plan.partial.read_bytes(), self.fixture.payload[:self.fixture.cut])
        self.assertIn(str(plan.partial), str(raised.exception))
        self.assertFalse(plan.target.exists())

    def test_local_failure_does_not_retry_or_replace_a_destination(self):
        plan = plan_download(self.source, {"downloads": self.root})
        with patch.object(Path, "open", side_effect=OSError("disk full")), \
             self.assertRaisesRegex(ScriptError, "disk full"):
            execute_download(plan, {})
        self.assertEqual(self.fixture.requests, [])
        self.assertFalse(plan.target.exists())

        def occupy_destination(arguments, **kwargs):
            plan.target.write_bytes(b"other file")
            plan.converted.write_bytes(b"converted fixture")

        self.fixture.requests.clear()
        plan = plan_download(self.source, {"downloads": self.root})
        with patch("songdownloader.media.run", side_effect=occupy_destination) as conversion, \
             patch("mutagen.mp3.MP3") as parse, redirect_stdout(io.StringIO()):
            parse.return_value.info.length = 3
            with self.assertRaises(ScriptError):
                execute_download(plan, {"ffmpeg": "fixture"})
        conversion.assert_called_once()
        self.assertEqual(plan.target.read_bytes(), b"other file")
        self.assertEqual(plan.partial.read_bytes(), self.fixture.payload)
        self.assertEqual(len(self.fixture.requests), 2)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("yt-dlp") and shutil.which("deno"),
                         "FFmpeg, yt-dlp and Deno required")
    def test_cli_download_only_resumes_webm_after_tcp_reset_and_publishes_one_mp3(self):
        settings = {"downloads": self.root / "downloads", "output": self.root / "library",
                    "tools": {name: shutil.which(name) for name in ("yt-dlp", "ffmpeg", "deno")}}
        webm = self.root / "fixture.webm"
        subprocess.run([settings["tools"]["ffmpeg"], "-nostdin", "-loglevel", "error", "-f", "lavfi",
                        "-i", "sine=frequency=400:duration=3", "-c:a", "libopus",
                        "-b:a", "256k", "-vbr", "off", str(webm)], check=True, timeout=20)
        self.fixture.payload = webm.read_bytes()
        self.fixture.cut = int(len(self.fixture.payload) * .977)
        self.fixture.interruption = "reset"

        def convert(arguments, **kwargs):
            reconstructed = Path(arguments[arguments.index("-i") + 1])
            self.assertEqual(reconstructed.read_bytes(), self.fixture.payload)
            return run(arguments, **kwargs)

        with patch("songdownloader.cli.load_settings", return_value=settings), \
             patch("songdownloader.media.probe", return_value=self.source), \
             patch("songdownloader.cli.interactive_terminal", return_value=True), \
             patch("songdownloader.media.run", side_effect=convert) as conversion, \
             patch("songdownloader.recognition.identify", side_effect=AssertionError("recognition")), \
             redirect_stdout(io.StringIO()) as output:
            for decline in ("", EOFError()):
                with patch("builtins.input", return_value=decline,
                           side_effect=decline if isinstance(decline, EOFError) else None):
                    self.assertEqual(main(["--download-only", YOUTUBE_URL]), 1)
                self.assertEqual(self.fixture.requests, [])
                self.assertFalse(settings["downloads"].exists())
            with patch("builtins.input", side_effect=["j"]) as consent:
                self.assertEqual(main(["--download-only", YOUTUBE_URL]), 0)
            consent.assert_called_once()

        conversion.assert_called_once()
        self.assertEqual(self.fixture.requests, [(None, None), (f"bytes={self.fixture.cut}-", '"original"')])
        self.assertTrue(self.fixture.completed_range.wait(2), "Server did not record the finished range")
        self.assertEqual(self.fixture.sent, [self.fixture.cut, len(self.fixture.payload) - self.fixture.cut])
        self.assertIn("Versuch 2/3", output.getvalue())
        self.assertIn("ConnectionResetError", output.getvalue())
        self.assertEqual(output.getvalue().count("In MP3 konvertieren"), 1)
        (saved,) = settings["downloads"].iterdir()
        self.assertEqual(saved.name, f"youtube-{self.source.item.item_id}.mp3")
        self.assertAlmostEqual(MP3(saved).info.length, 3, delta=.2)
        self.assertFalse(settings["output"].exists())
