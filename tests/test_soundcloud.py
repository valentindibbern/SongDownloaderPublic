"""Public source scope, two-stage consent and real offline audio operations."""
from contextlib import redirect_stdout, redirect_stderr
from dataclasses import replace
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from mutagen.id3 import ID3
from mutagen.mp3 import MP3
from songdownloader.cli import main
from songdownloader.diagnostics import Diagnostics
from songdownloader.media import (DownloadRejected, approve_download, download, execute_download,
                                  plan_download, show_download)
from songdownloader.metadata import source_proposal, itunes_proposals
from songdownloader.models import Candidate, Metadata, SourceResult
from songdownloader.selection import prepare_choices
from songdownloader.source_probe import base_arguments, probe, validate_probe
from songdownloader.sources import source_item, required_tools
from songdownloader.tools import ScriptError, capture_json, run
from tests.source_fixtures import checked, document, SOUNDCLOUD_URL


class SourceTests(unittest.TestCase):
    def test_dispatch_strips_only_documented_tracking_and_rejects_other_scope(self):
        self.assertEqual(source_item(SOUNDCLOUD_URL + '?utm_source=clipboard&si=tracking').canonical_url, SOUNDCLOUD_URL)
        self.assertEqual(source_item('http://m.soundcloud.com/artist/track/').canonical_url, SOUNDCLOUD_URL)
        for value in ('https://soundcloud.com.evil/artist/track', 'https://soundcloud.com@evil/artist/track',
                      'https://name:password@soundcloud.com/artist/track', 'https://soundcloud.com/artist',
                      'https://soundcloud.com/artist/sets/album', 'https://soundcloud.com/artist/tracks',
                      'https://soundcloud.com/stations/track', SOUNDCLOUD_URL + '/s-private',
                      SOUNDCLOUD_URL + '?secret_token=s-private', SOUNDCLOUD_URL + '?in=album',
                      SOUNDCLOUD_URL + '?unknown=x', SOUNDCLOUD_URL + '#token',
                      'https://on.soundcloud.com/short', 'file:///artist/track', SOUNDCLOUD_URL + '\n'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                source_item(value)

    def test_soundcloud_probe_is_read_only_restricted_and_needs_no_deno(self):
        item = source_item(SOUNDCLOUD_URL)
        self.assertEqual(required_tools(item.provider), ('yt-dlp', 'ffmpeg'))
        with patch('songdownloader.source_probe.capture_json', return_value=document()) as capture:
            result = probe(item, {'yt-dlp': 'fixture'})
        args = capture.call_args.args[0]
        self.assertEqual(args[args.index('--use-extractors') + 1], '^soundcloud$')
        self.assertIn('--skip-download', args)
        self.assertIn('--no-cache-dir', args)
        self.assertNotIn('--js-runtimes', args)
        self.assertEqual(result.item.item_id, '1234')
        self.assertNotIn('secret', repr(result))
        self.assertNotIn('webpage_url', result.document())

    def test_only_allowed_transport_fields_enter_frozen_document(self):
        raw = document(filepath='/escape', _filename='/escape', __postprocessors=[{'key': 'Exec'}], http_headers={'Cookie': 'private'})
        raw['formats'][0]['http_headers'] = {'Cookie': 'private', 'Authorization': 'Bearer secret', 'User-Agent': 'fixture'}
        result = validate_probe(raw, source_item(SOUNDCLOUD_URL)).document()
        self.assertEqual(set(result), {'id', 'title', 'duration', 'extractor', 'extractor_key', 'formats'})
        self.assertEqual(result['formats'][0]['http_headers'], {'User-Agent': 'fixture'})
        self.assertNotIn('private', json.dumps(result))
        self.assertNotIn('escape', json.dumps(result))

    def test_probe_rejects_collections_identity_access_previews_and_bad_durations(self):
        variants = [{'_type': 'playlist'}, {'entries': []}, {'extractor_key': 'Generic'}, {'extractor': 'generic'}, {'id': '../escape'},
                    {'webpage_url': 'https://soundcloud.com/other/track'}, {'availability': 'private'},
                    {'availability': 'needs_auth'}, {'availability': 'premium_only'}, {'is_private': True},
                    {'is_live': True}, {'live_status': {}}, {'is_preview': True}, {'duration': -1}, {'duration': float('inf')},
                    {'duration': True}, {'formats': []}]
        for values in variants:
            with self.subTest(values=values), self.assertRaises(ScriptError):
                validate_probe(document(**values), source_item(SOUNDCLOUD_URL))
        original = document('YouTube')
        self.assertEqual(validate_probe({**original, 'availability': 'unlisted'}, source_item(original['webpage_url'])).item.availability, 'unlisted')
        original['id'] = 'dQw4w9WgXcQ'
        with self.assertRaises(ScriptError):
            validate_probe(original, source_item(document('YouTube')['webpage_url']))

    def test_known_preview_and_unsafe_formats_cannot_be_selected(self):
        original = document()['formats'][0]
        for patch_value in ({'format_id': 'http_mp3_preview'}, {'format_note': 'Preview'},
                            {'url': 'https://cdn.test/preview/0/30/song'}, {'url': 'file:///local.mp3'},
                            {'url': 'https://user:password@cdn.test/song'}, {'has_drm': True},
                            {'ext': '../mp3'}, {'ext': {}}, {'protocol': {}}, {'protocol': 'file'}, {'vcodec': 'h264'}):
            with self.subTest(patch_value=patch_value), self.assertRaises(ScriptError):
                validate_probe(document(formats=[{**original, **patch_value}]), source_item(SOUNDCLOUD_URL))
        result = validate_probe(document(formats=[{**original, 'format_id': 'preview'}, original]), source_item(SOUNDCLOUD_URL))
        self.assertEqual(result.audio.format_id, 'http_mp3')

    def test_metadata_never_invents_artist_from_uploader_or_combines_releases(self):
        item = checked('SoundCloud').item
        source = source_proposal(item.context())
        self.assertEqual(source.candidates[0].key, 'sc')
        self.assertEqual(source.candidates[0].metadata.source, 'SoundCloud')
        self.assertEqual(source.candidates[0].provenance, (('title', 'SoundCloud'), ('artist', 'SoundCloud')))
        incomplete = source_proposal(replace(item, track='', artist='').context())
        self.assertFalse(incomplete.candidates[0].metadata.identified)
        with tempfile.TemporaryDirectory() as temp:
            choices, main_key, _ = prepare_choices((incomplete,), Path(temp), Path(temp) / 'source.mp3')
            self.assertFalse(choices[0].selectable)
            conflict = SourceResult('Shazam', 'conflict', 'conflict', (Candidate('s1', Metadata('Other', 'Artist'), '', True), Candidate('s2', Metadata('Another', 'Artist'), '', True)))
            self.assertIsNone(prepare_choices((conflict, source), Path(temp), Path(temp)/'source.mp3')[1])
        record = {'kind': 'song', 'collectionId': 1, 'trackId': 2, 'trackName': 'Track', 'artistName': 'Artist', 'collectionArtistName': 'Artist'}
        with patch('songdownloader.metadata.query_itunes', return_value=[record]):
            result = itunes_proposals(None, item.context())
        self.assertIn('SoundCloud', result.candidates[0].evidence)
        self.assertNotIn('YouTube', result.candidates[0].evidence)


class ConsentAndFailureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.cfg = {'downloads': self.root/'downloads', 'tools': {'yt-dlp': 'fixture', 'ffmpeg': 'fixture'}}
        self.source = checked('SoundCloud')

    def test_rejection_enter_eof_cancel_and_noninteractive_never_create_downloads(self):
        for answer in ('n', '', 'invalid', EOFError(), KeyboardInterrupt()):
            with self.subTest(answer=answer), patch('songdownloader.media.probe', return_value=self.source), \
                 patch('songdownloader.cli.interactive_terminal', return_value=True), \
                 patch('builtins.input', side_effect=answer if isinstance(answer, BaseException) else None, return_value=answer), \
                 patch('songdownloader.media.execute_download') as execute, redirect_stdout(io.StringIO()):
                with self.assertRaises(KeyboardInterrupt if isinstance(answer, KeyboardInterrupt) else DownloadRejected):
                    download(SOUNDCLOUD_URL, self.cfg)
                execute.assert_not_called()
                self.assertFalse(self.cfg['downloads'].exists())
        with patch('songdownloader.cli.interactive_terminal', return_value=False), patch('songdownloader.cli.download') as dl, \
             redirect_stderr(io.StringIO()):
            self.assertEqual(main([SOUNDCLOUD_URL]), 1)
            dl.assert_not_called()

    def test_real_piped_input_cannot_start_soundcloud_processing(self):
        script = Path(__file__).resolve().parents[1]/'songdl.py'
        result = subprocess.run([sys.executable, str(script), '--downloads', str(self.cfg['downloads']), SOUNDCLOUD_URL],
                                input='j\nsc\n', capture_output=True, text=True, encoding='utf-8', timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn('interaktives Terminal', result.stderr)
        self.assertNotIn('Download prüfen', result.stdout)
        self.assertFalse(self.cfg['downloads'].exists())

    def test_preview_discloses_exact_paths_and_unknowns_without_signed_media_url(self):
        plan = plan_download(replace(self.source, item=replace(self.source.item, duration=None)), self.cfg)
        for verbose in (False, True):
            with self.subTest(verbose=verbose), redirect_stdout(io.StringIO()) as output:
                show_download(plan, verbose=verbose)
                text = output.getvalue()
                self.assertIn(str(plan.target), text)
                self.assertEqual(text.count(str(plan.stage)), 1)
                for filename in (plan.raw.name, f'{plan.raw.name}.part', f'{plan.raw.name}.part-Frag<N>',
                                 f'{plan.raw.name}.ytdl', f'audio.temp.{plan.source.audio.ext}',
                                 plan.converted.name, 'audio.temp.mp3', 'result.json'):
                    self.assertEqual(filename in text, verbose, filename)
                self.assertIn('nicht angegeben', text)
                self.assertIn('Vollständigkeit nicht unabhängig', text)
                self.assertNotIn('secret', text)
        self.assertFalse(plan.root.exists())

    def test_collision_and_post_preview_link_never_overwrite(self):
        self.cfg['downloads'].mkdir()
        first = plan_download(self.source, self.cfg)
        first.target.write_bytes(b'unrelated')
        second = plan_download(self.source, self.cfg)
        self.assertNotEqual(first.target, second.target)
        with self.assertRaises(ScriptError):
            execute_download(first, self.cfg['tools'])
        self.assertEqual(first.target.read_bytes(), b'unrelated')
        self.assertFalse(first.stage.exists())
        outside = self.root/'outside'
        outside.mkdir()
        try:
            second.stage.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        with self.assertRaises(ScriptError):
            execute_download(second, self.cfg['tools'])
        self.assertEqual(list(outside.iterdir()), [])

    def test_unexpected_report_and_cancellation_preserve_stage_and_cause(self):
        for changed in ({'id': '999'}, {'format_id': 'other'}, {'filepath': str(self.root/'escape.mp3')}, None):
            plan = plan_download(self.source, self.cfg)
            def execute(args, **kwargs):
                plan.raw.write_bytes(b'original retained')
                if changed is None:
                    raise KeyboardInterrupt()
                (plan.stage/'result.json').write_text(json.dumps({'id': '1234', 'format_id': self.source.audio.format_id, 'filepath': str(plan.converted), **changed}), encoding='utf-8')
            with patch('songdownloader.media.run', side_effect=execute), \
                 self.assertRaises(KeyboardInterrupt if changed is None else ScriptError) as error:
                execute_download(plan, self.cfg['tools'])
            self.assertIn(str(plan.stage), str(error.exception))
            self.assertEqual(plan.raw.read_bytes(), b'original retained')
            self.assertFalse(plan.target.exists())

    def test_bounded_probe_processes_time_size_errors_and_input_pipe(self):
        self.assertEqual(capture_json([sys.executable, '-c', 'print("{\\"id\\":1}")']), {'id': 1})
        for script, options in [('import time; time.sleep(10)', {'timeout': .1}),
                                ('print("x"*100000)', {'limit': 1000}), ('print("not json")', {}),
                                ('import sys; print("https://cdn.test/audio?token=private",file=sys.stderr);sys.exit(7)', {})]:
            with self.subTest(script=script), self.assertRaises(ScriptError) as error:
                capture_json([sys.executable, '-c', script], **options)
            self.assertNotIn('token=private', str(error.exception))
        lines = []
        run([sys.executable, '-c', 'import sys; print(len(sys.stdin.read()))'], input_text='x'*1000000, on_line=lines.append)
        self.assertEqual(''.join(lines).strip(), '1000000')

    def test_warning_and_failure_diagnostics_do_not_persist_signed_media_urls(self):
        plan = plan_download(self.source, self.cfg)
        diag = Diagnostics(self.root/'logs')
        command = [sys.executable, '-c', 'import sys;print("WARNING: https://cdn.test/file?token=secret");sys.exit(7)']
        with patch('songdownloader.media.download_arguments', return_value=command), \
             redirect_stdout(io.StringIO()) as output, self.assertRaises(ScriptError) as error:
            execute_download(plan, self.cfg['tools'], diagnostics=diag)
        diag.close()
        logs = ''.join(p.read_text(encoding='utf-8') for p in diag.folder.iterdir())
        for value in (logs, output.getvalue(), str(error.exception)):
            self.assertNotIn('token=secret', value)
            self.assertNotIn('cdn.test', value)
        self.assertTrue(plan.stage.exists())


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('yt-dlp'), 'FFmpeg and yt-dlp required')
class OfflineAudioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.wav = self.root/'tone.wav'
        subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=3', str(self.wav)], check=True, capture_output=True)
        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, *args): pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(self.root)))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        raw = document()
        raw['formats'][0].update(url=f'http://127.0.0.1:{self.server.server_port}/tone.wav', ext='wav', protocol='http', acodec='pcm_s16le')
        self.source = validate_probe(raw, source_item(SOUNDCLOUD_URL))
        self.cfg = {'tools': {name: shutil.which(name) for name in ('yt-dlp', 'ffmpeg')}, 'output': self.root/'Music', 'downloads': self.root/'100% downloads'}

    def test_real_frozen_download_conversion_quality_and_no_raw_probe_persistence(self):
        for quality in ('0', '192K'):
            self.cfg['audio_quality'] = quality
            plan = plan_download(self.source, self.cfg)
            audio = execute_download(plan, self.cfg['tools'])
            self.assertEqual(audio, plan.target)
            self.assertGreater(MP3(audio).info.length, 2.9)
            self.assertFalse(plan.stage.exists())
            if quality == '192K':
                self.assertAlmostEqual(MP3(audio).info.bitrate, 192000, delta=1000)
            result = subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-i', str(audio), '-f', 'null', '-'], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(list(self.cfg['downloads'].glob('*.mp3'))), 2)

    def test_cli_two_consents_soundcloud_metadata_and_retained_rejection(self):
        for final in ('n', 'sc'):
            with patch('songdownloader.cli.load_settings', return_value=self.cfg), \
                 patch('songdownloader.media.probe', return_value=self.source), \
                 patch('songdownloader.cli.interactive_terminal', return_value=True), \
                 patch('songdownloader.recognition.identify', return_value=SourceResult('Shazam', 'technical_failure', 'controlled unavailable')), \
                 patch('songdownloader.metadata.itunes_proposals', return_value=SourceResult('iTunes', 'no_match', 'controlled')), \
                 patch('builtins.input', side_effect=['j', final]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main([SOUNDCLOUD_URL]), 1 if final == 'n' else 0)
            text = output.getvalue().replace('\n', '')
            self.assertIn('Download prüfen', text)
            self.assertIn('[sc] SoundCloud', text)
            self.assertNotIn('YouTube', text)
        target = self.cfg['output']/'Artist/single/Track.mp3'
        self.assertEqual(str(ID3(target)['TIT2']), 'Track')
        self.assertIn(str(target), text)
        self.assertEqual(len(list(self.cfg['downloads'].glob('*.mp3'))), 1)

    def test_download_only_asks_once_and_keeps_playable_mp3(self):
        with patch('songdownloader.cli.load_settings', return_value=self.cfg), \
             patch('songdownloader.media.probe', return_value=self.source), \
             patch('songdownloader.cli.interactive_terminal', return_value=True), \
             patch('songdownloader.recognition.identify', side_effect=AssertionError('recognition')), \
             patch('songdownloader.metadata.itunes_proposals', side_effect=AssertionError('catalogue')), \
             patch('songdownloader.library.save_confirmed', side_effect=AssertionError('filing')):
            args = ['--download-only', SOUNDCLOUD_URL]
            with patch('builtins.input', return_value=''), redirect_stdout(io.StringIO()):
                self.assertEqual(main(args), 1)
            self.assertFalse(self.cfg['downloads'].exists())
            with patch('builtins.input', return_value='j'), \
                 patch('songdownloader.media.execute_download', side_effect=ScriptError('fixture conversion failed')), \
                 redirect_stdout(io.StringIO()) as failed_output, redirect_stderr(io.StringIO()) as failed_error:
                self.assertEqual(main(args), 1)
            self.assertNotIn('MP3 gespeichert', failed_output.getvalue())
            self.assertIn('fixture conversion failed', failed_error.getvalue())
            with patch('builtins.input', side_effect=['j']) as prompt, redirect_stdout(io.StringIO()) as output, \
                 patch('songdownloader.cli.Diagnostics', side_effect=AssertionError('logs')):
                self.assertEqual(main(['--verbose', *args]), 0)
            prompt.assert_called_once()

        (audio,) = self.cfg['downloads'].iterdir()
        self.assertGreater(MP3(audio).info.length, 2.9)
        self.assertFalse(self.cfg['output'].exists())
        text = output.getvalue().replace('\n', '')
        self.assertIn(f'MP3-Ziel: {audio}', text)
        self.assertIn('Nach dem Speichern endet der Lauf', text)
        self.assertNotIn('Tags und Bibliotheksziel', text)
        self.assertIn(f'MP3 gespeichert: {audio}', text)
        self.assertIn('Audioformat:', text)
        self.assertIn('In MP3 konvertieren', text)

    def test_late_publication_failure_retains_full_source_without_overwriting(self):
        plan = plan_download(self.source, self.cfg)
        with patch('songdownloader.media.os.rename', side_effect=FileExistsError('late collision')), \
             patch('songdownloader.media.os.link', side_effect=FileExistsError('late collision')), \
             self.assertRaises(ScriptError) as error:
            execute_download(plan, self.cfg['tools'])
        self.assertIn('late collision', str(error.exception))
        self.assertTrue(plan.raw.is_file())
        self.assertTrue(plan.converted.is_file())
        self.assertFalse(plan.target.exists())

    def test_failed_expired_transport_never_falls_back_to_provider_extraction(self):
        source = replace(self.source, audio=replace(self.source.audio, url=f'http://127.0.0.1:{self.server.server_port}/missing.wav'))
        plan = plan_download(source, self.cfg)
        with self.assertRaises(ScriptError) as error:
            execute_download(plan, self.cfg['tools'])
        self.assertNotIn('trying with URL', str(error.exception))
        self.assertFalse(plan.target.exists())
        self.assertTrue(plan.stage.is_dir())

    def test_complete_hls_succeeds_but_missing_fragment_cannot_be_published(self):
        manifest = self.root/'stream.m3u8'
        subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-i', str(self.wav), '-c:a', 'aac',
                        '-hls_time', '1', '-hls_list_size', '0', '-f', 'hls', str(manifest)], check=True, capture_output=True)
        source = replace(self.source, audio=replace(self.source.audio,
                         url=f'http://127.0.0.1:{self.server.server_port}/stream.m3u8', ext='m4a', protocol='m3u8_native', acodec='aac'))
        complete = plan_download(source, self.cfg)
        with redirect_stdout(io.StringIO()):
            audio = execute_download(complete, self.cfg['tools'])
        self.assertGreater(MP3(audio).info.length, 2.9)
        next(self.root.glob('stream*.ts')).unlink()
        plan = plan_download(source, self.cfg)
        with redirect_stdout(io.StringIO()), self.assertRaises(ScriptError):
            execute_download(plan, self.cfg['tools'])
        self.assertFalse(plan.target.exists())
        self.assertTrue(plan.stage.is_dir())
