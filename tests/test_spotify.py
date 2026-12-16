"""Credential-free title hints, bounded choices and independent file consent."""
from contextlib import redirect_stdout, redirect_stderr
from dataclasses import replace
from http.client import HTTPException
import io
import json
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from songdownloader.cli import main
from songdownloader.media import DownloadRejected, download
from songdownloader.models import Candidate, Metadata, SourceResult
from songdownloader.sources import source_item, required_tools
from songdownloader.spotify import VideoChoice, resolve_title, validate_hint, find_choices, select_audio
from songdownloader.tools import ScriptError
from tests.source_fixtures import checked

URL = 'https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT'


def hint_response(**values):
    return {'provider_name': 'Spotify', 'type': 'rich', 'title': 'Never Gonna Give You Up',
            'iframe_url': 'https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT', **values}


def hint():
    return validate_hint(hint_response(), source_item(URL))


def youtube(identifier='jNQXAC9IVRw', title='Rick Astley - Never Gonna Give You Up (Official Video)'):
    original = checked('YouTube')
    return replace(original, item=replace(original.item, item_id=identifier,
                   canonical_url='https://www.youtube.com/watch?v='+identifier, title=title))


class SpotifyTests(unittest.TestCase):
    def test_url_scope_tracking_and_tools(self):
        self.assertEqual(source_item(URL+'?si=tracking').canonical_url, URL)
        self.assertEqual(required_tools('Spotify'), ('yt-dlp','ffmpeg','deno'))
        for value in (URL+'?token=private', URL+'#part', URL.replace('/track/','/album/'),
                      URL.replace('open.spotify.com','spotify.link'), URL.replace('https://','https://user:pass@'),
                      URL.replace('/track/','/intl-de/track/'), URL[:-1], URL.replace('https:','http:')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                source_item(value)

    def test_hint_validates_identity_and_never_infers_metadata(self):
        self.assertEqual(hint().title, 'Never Gonna Give You Up')
        self.assertFalse(hasattr(hint(), 'artist'))
        for values in ({'title':''},{'provider_name':'other'},{'type':'link'},
                       {'iframe_url':'https://evil.test/embed/track/4cOdK2wGLETKBW3PvgPWqT'},
                       {'iframe_url':'https://open.spotify.com/embed/track/6cOdK2wGLETKBW3PvgPWqT'},
                       {'iframe_url':None}):
            with self.subTest(values=values), self.assertRaises((ScriptError, ValueError)):
                validate_hint(hint_response(**values), source_item(URL))
        doc=hint_response();doc.pop('iframe_url');doc['html']='<iframe src="https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT?utm_source=oembed"></iframe>'
        self.assertEqual(validate_hint(doc, source_item(URL)).item_id, source_item(URL).item_id)

    def test_public_http_request_no_credentials_bounded_body_no_retries(self):
        response=io.BytesIO(json.dumps(hint_response()).encode())
        opener=Mock();opener.open.return_value=response
        with patch('songdownloader.spotify.build_opener',return_value=opener):
            result=resolve_title(source_item(URL))
        request=opener.open.call_args.args[0]
        self.assertEqual(result,hint())
        self.assertFalse(request.has_header('Authorization'))
        self.assertFalse(request.has_header('Cookie'))
        self.assertTrue(request.full_url.startswith('https://open.spotify.com/oembed?url='))
        self.assertEqual(opener.open.call_count,1)
        for failure in (TimeoutError(), HTTPException('bad response')):
            opener = Mock()
            opener.open.side_effect = failure
            with self.subTest(failure=failure), patch('songdownloader.spotify.build_opener', return_value=opener), \
                 self.assertRaisesRegex(ScriptError, 'Netzwerkfehler'):
                resolve_title(source_item(URL))
            self.assertEqual(opener.open.call_count, 1)
        for content in (b'x'*70000,b'not-json',b'[]'):
            opener=Mock();opener.open.return_value=io.BytesIO(content)
            with patch('songdownloader.spotify.build_opener',return_value=opener),self.assertRaises(ScriptError):
                resolve_title(source_item(URL))
        opener=Mock();opener.open.side_effect=HTTPError('https://open.spotify.com/oembed',429,'rate',{'Retry-After':'30'},None)
        with patch('songdownloader.spotify.build_opener',return_value=opener),self.assertRaisesRegex(ScriptError,'429.*30'):
            resolve_title(source_item(URL))
        self.assertEqual(opener.open.call_count,1)

    def test_search_and_probe_are_bounded_and_duplicates_versions_rejected(self):
        entries=[{'id':'jNQXAC9IVRw'}, {'id':'jNQXAC9IVRw'}, {'id':'dQw4w9WgXcQ'}, {'id':'xpWIdf-tCFc'}, {'id':'invalid'}, {'id':'AAAAAAAAAAA'}]
        response={'_type':'playlist','extractor_key':'YoutubeSearch','entries':entries}
        def detail(item,tools):
            title='Other Song' if item.item_id=='xpWIdf-tCFc' else 'Never Gonna Give You Up Live' if item.item_id=='dQw4w9WgXcQ' else youtube().item.title
            return youtube(item.item_id,title)
        with patch('songdownloader.spotify.capture_json',return_value=response) as capture, patch('songdownloader.spotify.probe',side_effect=detail) as probe:
            choices,rejected=find_choices(hint(),{'yt-dlp':'fixture','deno':'fixture'})
        self.assertEqual([c.key for c in choices],['v1'])
        self.assertEqual(probe.call_count,3)
        self.assertEqual(len(rejected),4)
        args=capture.call_args.args[0]
        self.assertEqual(args[-1],'ytsearch5:Never Gonna Give You Up')
        self.assertEqual(args[args.index('--use-extractors')+1],'^youtube:search$')
        self.assertIn('--skip-download',args)

    def test_search_allows_at_most_five_detail_probes_and_stops_on_rate_limit(self):
        entries=[{'id':str(n).zfill(11)} for n in range(1,9)]
        doc={'_type':'playlist','extractor_key':'YoutubeSearch','entries':entries}
        with patch('songdownloader.spotify.capture_json',return_value=doc), patch('songdownloader.spotify.probe',side_effect=lambda item,tools:youtube(item.item_id)) as probe:
            self.assertEqual(len(find_choices(hint(),{'yt-dlp':'x','deno':'x'})[0]),5)
            self.assertEqual(probe.call_count,5)
        with patch('songdownloader.spotify.capture_json',return_value=doc), patch('songdownloader.spotify.probe',side_effect=ScriptError('HTTP 429')) as probe,self.assertRaises(ScriptError):
            find_choices(hint(),{'yt-dlp':'x','deno':'x'})
        self.assertEqual(probe.call_count,1)

    def test_explicit_key_only_rejection_eof_cancel_and_no_table_replay(self):
        choices=(VideoChoice('v1',youtube()),)
        with patch('songdownloader.cli.interactive_terminal',return_value=True),patch('builtins.input',side_effect=['y','1','v1']),redirect_stdout(io.StringIO()) as output:
            self.assertEqual(select_audio(hint(),choices),choices[0].source)
        self.assertEqual(output.getvalue().count('[v1]'),1)
        self.assertIn('Nur Titelsuche',output.getvalue())
        for value in ('','n',EOFError(),KeyboardInterrupt()):
            with patch('songdownloader.cli.interactive_terminal',return_value=True),patch('builtins.input',side_effect=value if isinstance(value,BaseException) else None,return_value=value),redirect_stdout(io.StringIO()),self.assertRaises(KeyboardInterrupt if isinstance(value,KeyboardInterrupt) else DownloadRejected):
                select_audio(hint(),choices)
        with patch('songdownloader.cli.interactive_terminal',return_value=False),self.assertRaises(DownloadRejected):
            select_audio(hint(),choices)

    def test_approved_source_identity_cannot_be_swapped(self):
        with tempfile.TemporaryDirectory() as tmp,patch('songdownloader.media.probe') as probe,self.assertRaises(ScriptError):
            download('https://youtu.be/dQw4w9WgXcQ',{'audio_quality':'0','tools':{},'downloads':Path(tmp)},selected_source=youtube())
        probe.assert_not_called()

    def test_real_pipe_cannot_resolve_or_search(self):
        script=Path(__file__).resolve().parents[1]/'songdl.py'
        result=subprocess.run([sys.executable,str(script),URL],input='v1\nj\ny\n',capture_output=True,text=True,encoding='utf-8',timeout=10)
        self.assertEqual(result.returncode,1)
        self.assertIn('interaktives Terminal',result.stderr)
        self.assertNotIn('Titelvorschau',result.stdout)

    def test_malformed_and_empty_search_cannot_offer_or_write_audio(self):
        entries = [{'id': 'jNQXAC9IVRw', '_type': {}}, {'id': 'dQw4w9WgXcQ', 'url': {}}]
        for values in (entries, []):
            document = {'_type': 'playlist', 'extractor_key': 'YoutubeSearch', 'entries': values}
            with patch('songdownloader.spotify.capture_json', return_value=document), \
                 patch('songdownloader.spotify.probe') as probe:
                choices, rejected = find_choices(hint(), {'yt-dlp': 'x', 'deno': 'x'})
            self.assertEqual(choices, ())
            probe.assert_not_called()
            with patch('songdownloader.cli.interactive_terminal', return_value=True), \
                 patch('builtins.input') as read, redirect_stdout(io.StringIO()), \
                 self.assertRaises(DownloadRejected):
                select_audio(hint(), choices, rejected)
            read.assert_not_called()

    def test_title_failure_stops_before_search_and_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {'tools': {}, 'output': Path(tmp)/'Music', 'downloads': Path(tmp)/'downloads'}
            with patch('songdownloader.cli.load_settings', return_value=cfg), \
                 patch('songdownloader.cli.find_tool', return_value='unused'), \
                 patch('songdownloader.cli.interactive_terminal', return_value=True), \
                 patch('songdownloader.spotify.resolve_title', side_effect=ScriptError('HTTP 429')), \
                 patch('songdownloader.spotify.find_choices') as search, \
                 patch('songdownloader.cli.download') as download, redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(main([URL]), 1)
            search.assert_not_called()
            download.assert_not_called()
            self.assertIn('Spotify-Titelvorschau', errors.getvalue())
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_recognized_different_song_suppresses_main_recommendation(self):
        recognized = SourceResult('Shazam', 'results', 'controlled', (
            Candidate('s', Metadata(title='Different song', artist='Other artist'), 'controlled', True),))
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {'tools': {}, 'output': Path(tmp), 'downloads': Path(tmp)/'downloads'}
            with patch('songdownloader.cli.load_settings', return_value=cfg), \
                 patch('songdownloader.cli.find_tool', return_value='unused'), \
                 patch('songdownloader.cli.interactive_terminal', return_value=True), \
                 patch('songdownloader.spotify.resolve_title', return_value=hint()), \
                 patch('songdownloader.spotify.find_choices', return_value=((), ())), \
                 patch('songdownloader.spotify.select_audio', return_value=youtube()), \
                 patch('songdownloader.cli.download', return_value=Path(tmp)/'audio.mp3'), \
                 patch('songdownloader.recognition.identify', return_value=recognized), \
                 patch('songdownloader.metadata.itunes_proposals', return_value=SourceResult('iTunes', 'no_match', 'controlled')), \
                 patch('songdownloader.selection.select', return_value=(None, 'rejected')) as select, \
                 redirect_stdout(io.StringIO()):
                self.assertEqual(main([URL]), 1)
            self.assertIsNone(select.call_args.args[1])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('yt-dlp'), 'FFmpeg and yt-dlp required')
class SpotifyWorkflowTests(unittest.TestCase):
    def test_three_decisions_real_conversion_tagging_and_unchanged_rejection(self):
        # Reuse the existing actual HTTP/FFmpeg fixture, substituting only the
        # external title/search/recognition services; filesystem code stays real.
        from tests.test_soundcloud import OfflineAudioTests
        fixture=OfflineAudioTests()
        fixture.setUp()
        try:
            source=replace(fixture.source,item=replace(youtube().item,track='Chosen title',artist='Chosen artist'))
            fixture.cfg['tools']['deno']='unused-for-frozen-input'
            retained = None
            for answers,expected in ((['n'],1),(['v1','n'],1),(['v1','j','n'],1),(['v1','j','yt'],0)):
                with self.subTest(answers=answers),patch('songdownloader.cli.load_settings',return_value=fixture.cfg), \
                     patch('songdownloader.cli.find_tool',side_effect=lambda name,value:value), \
                     patch('songdownloader.cli.interactive_terminal',return_value=True), \
                     patch('songdownloader.spotify.resolve_title',return_value=hint()), \
                     patch('songdownloader.spotify.find_choices',return_value=((VideoChoice('v1',source),),())), \
                     patch('songdownloader.recognition.identify',return_value=SourceResult('Shazam','no_match','controlled')), \
                     patch('songdownloader.metadata.itunes_proposals',return_value=SourceResult('iTunes','no_match','controlled')), \
                     patch('builtins.input',side_effect=answers),redirect_stdout(io.StringIO()) as output,redirect_stderr(io.StringIO()) as errors:
                    self.assertEqual(main([URL]),expected,errors.getvalue())
                if len(answers)<3:
                    self.assertFalse(fixture.cfg['downloads'].exists())
                    self.assertFalse(fixture.cfg['output'].exists())
                else:
                    self.assertIn('Spotify-Titelvorschau',output.getvalue())
                    self.assertNotIn('[sp]',output.getvalue())
                    if expected:
                        path = next(fixture.cfg['downloads'].glob('*.mp3'))
                        retained = path, path.read_bytes()
            from mutagen.id3 import ID3
            target=fixture.cfg['output']/'Chosen artist/single/Chosen title.mp3'
            self.assertEqual(str(ID3(target)['TIT2']),'Chosen title')
            self.assertEqual(len(list(fixture.cfg['downloads'].glob('*.mp3'))),1)
            self.assertEqual(retained[0].read_bytes(),retained[1])
        finally:
            fixture.doCleanups()
