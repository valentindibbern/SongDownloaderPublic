import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from songdownloader.media import clean_video_url, download
from songdownloader.progress import DownloadProgress, PREFIX
from songdownloader.tools import ScriptError, run
from dataclasses import replace
from tests.source_fixtures import checked


def update(**values):
    return PREFIX + json.dumps({"status": "downloading", **values}) + "\n"


class VideoURLTests(unittest.TestCase):
    def test_user_radio_link_becomes_single_video(self):
        self.assertEqual(
            clean_video_url("https://www.youtube.com/watch?v=xpWIdf-tCFc&list=RDxpWIdf-tCFc&start_radio=1"),
            "https://www.youtube.com/watch?v=xpWIdf-tCFc")

    def test_order_short_links_and_other_video_forms(self):
        for link in (
            "https://www.youtube.com/watch?list=RD&si=abc&v=xpWIdf-tCFc&t=90#time",
            "https://youtu.be/xpWIdf-tCFc?si=abc&t=1",
            "https://music.youtube.com/watch?v=xpWIdf-tCFc&feature=share",
            "https://m.youtube.com/watch?v=xpWIdf-tCFc&index=5",
            "https://www.youtube.com/shorts/xpWIdf-tCFc?si=abc",
            "https://www.youtube.com/embed/xpWIdf-tCFc?start=20",
        ):
            with self.subTest(link=link):
                self.assertEqual(clean_video_url(link), "https://www.youtube.com/watch?v=xpWIdf-tCFc")

    def test_non_video_urls_are_rejected(self):
        for link in ("https://youtube.com/playlist?list=PL123", "https://youtube.com/@artist",
                     "https://example.com/watch?v=xpWIdf-tCFc", "https://youtu.be/short",
                     "https://youtube.com/watch?v=xpWIdf-tCFc&v=jNQXAC9IVRw"):
            with self.subTest(link=link), self.assertRaises(ValueError):
                clean_video_url(link)

    def test_clean_url_reaches_downloader(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            audio = folder / "result.mp3"
            audio.write_bytes(b"test")
            source = checked()
            source = replace(source, item=replace(source.item, item_id="xpWIdf-tCFc", canonical_url="https://www.youtube.com/watch?v=xpWIdf-tCFc"))
            cfg = {"downloads": folder, "tools": {name: name for name in ("yt-dlp", "ffmpeg", "deno")}}
            with patch("songdownloader.media.probe", return_value=source) as probe, \
                 patch("songdownloader.media.execute_download", return_value=audio), \
                 patch("songdownloader.cli.interactive_terminal", return_value=True), patch("builtins.input", return_value="j"):
                self.assertEqual(download("https://youtu.be/xpWIdf-tCFc?list=RD&start_radio=1", cfg), audio)
            self.assertEqual(probe.call_args.args[0].canonical_url, "https://www.youtube.com/watch?v=xpWIdf-tCFc")


class ProgressTests(unittest.TestCase):
    def test_interactive_updates_reuse_one_line_and_finish_cleanly(self):
        stream = io.StringIO()
        progress = DownloadProgress(stream, interactive=True)
        progress.line(update(downloaded=20, total=100, eta=12))
        progress.line(update(downloaded=60, total=100, eta=3))
        self.assertNotIn("\n", stream.getvalue())
        self.assertEqual(stream.getvalue().count("\r"), 2)
        self.assertIn("#", stream.getvalue())
        progress.line(update(status="finished", downloaded=100, total=100))
        self.assertEqual(stream.getvalue().count("\n"), 1)
        self.assertIn("100.0%", stream.getvalue())
        progress.line("[ExtractAudio] Konvertierung läuft\n")
        self.assertTrue(stream.getvalue().endswith("Konvertierung läuft\n"))

    def test_unknown_total_does_not_invent_a_percentage(self):
        stream = io.StringIO()
        progress = DownloadProgress(stream, interactive=True)
        progress.line(update(downloaded=1024, total="NA", eta=None))
        self.assertNotIn("%", stream.getvalue())
        progress.close()

    def test_redirected_progress_leaves_error_reporting_to_the_caller(self):
        stream = io.StringIO()
        progress = DownloadProgress(stream, interactive=False)
        for value in range(50):
            progress.line(update(downloaded=value, total=100))
        progress.line(update(status="finished", downloaded=100, total=100))
        progress.line("ERROR: Verbindung unterbrochen\n")
        self.assertNotIn("\r", stream.getvalue())
        self.assertEqual(len(stream.getvalue().splitlines()), 1)
        self.assertIn("Download abgeschlossen", stream.getvalue())

    def test_message_clears_shortened_bar_and_next_output_is_separate(self):
        stream = io.StringIO()
        progress = DownloadProgress(stream, interactive=True)
        with patch("songdownloader.terminal.shutil.get_terminal_size", return_value=os.terminal_size((80, 24))):
            progress.line(update(downloaded=1, total=100, eta=10000))
            progress.line(update(downloaded=2, total=100, eta=1))
        self.assertTrue(stream.getvalue().endswith("    "))
        progress.line("WARNING: Test\n")
        self.assertIn("\nWARNING: Test\n", stream.getvalue())

    def test_real_child_streams_messages_and_reports_exit_code(self):
        lines = []
        with self.assertRaises(ScriptError):
            run([sys.executable, "-c", "import sys; print('Fortschritt'); print('Fehler',file=sys.stderr); sys.exit(7)"], on_line=lines.append)
        self.assertEqual(set(line.strip() for line in lines), {"Fortschritt", "Fehler"})


if __name__ == "__main__":
    unittest.main()
