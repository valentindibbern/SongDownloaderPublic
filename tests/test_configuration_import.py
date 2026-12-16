"""Real settings merges, path semantics, consent and publication failure safety."""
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
from songdownloader.cli import main
from songdownloader.configuration_import import propose_import
from songdownloader.config_commands import publish_change, write_exclusive


class ImportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / 'checkout/settings.json'
        self.source.parent.mkdir()
        self.target = self.root / 'installed/settings.json'
        self.source.write_text('{"audio_quality":"192K"}', encoding='utf-8')
        project = patch.object(installation, 'PROJECT', self.root)
        project.start()
        self.addCleanup(project.stop)
        music = patch('songdownloader.config.music_folder', return_value=self.root/'Music')
        music.start()
        self.addCleanup(music.stop)

    def call(self, answer='n', interactive=True):
        with patch('songdownloader.cli.interactive_terminal', return_value=interactive), \
             patch('builtins.input', side_effect=answer if isinstance(answer, BaseException) else None,
                   return_value=answer), redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()) as errors:
            code = main(['--config', str(self.target), 'config', 'import', str(self.source)])
        return code, output.getvalue(), errors.getvalue()

    def test_merge_rebases_paths_preserves_source_private_target_and_backup(self):
        self.source.write_text(json.dumps({'output':'Music', 'downloads':'Incoming', 'layout':'flat',
            'tools':{'ffmpeg':'bin/ffmpeg', 'deno':'deno', 'unrelated':'source-private'},
            'credentials':{'token':'source-secret'}}), encoding='utf-8')
        self.target.parent.mkdir()
        original = b'{ "path_template":"{artist}/{title}", "layout":"custom", "tools":{"unrelated":"target-private"}, "private":"keep" }\n'
        self.target.write_bytes(original)
        source_bytes = self.source.read_bytes()
        code, output, errors = self.call('j')
        self.assertEqual(code, 0, errors)
        data = json.loads(self.target.read_text())
        self.assertEqual(data['output'], str(self.source.parent/'Music'))
        self.assertEqual(data['downloads'], str(self.source.parent/'Incoming'))
        self.assertEqual(data['tools']['ffmpeg'], str(self.source.parent/'bin/ffmpeg'))
        self.assertEqual(data['tools']['deno'], 'deno')
        self.assertEqual(data['tools']['unrelated'], 'target-private')
        self.assertEqual(data['private'], 'keep')
        self.assertNotIn('credentials', data)
        self.assertNotIn('path_template', data)
        self.assertEqual(data['layout'], 'flat')
        self.assertEqual(self.source.read_bytes(), source_bytes)
        self.assertEqual(next(self.target.parent.glob('.songdl-config-backup-*')).read_bytes(), original)
        self.assertNotIn('source-private', output)
        self.assertNotIn('source-secret', output)
        self.assertIn(str(self.source), output)
        self.assertIn(str(self.target), output)
        self.assertFalse((self.source.parent/'Music').exists())
        self.assertFalse((self.source.parent/'Incoming').exists())

    def test_rejection_enter_eof_invalid_cancel_and_noninteractive_never_write(self):
        for answer in ('n', '', 'maybe', EOFError(), KeyboardInterrupt()):
            with self.subTest(answer=type(answer).__name__):
                code, _, _ = self.call(answer)
                self.assertEqual(code, 130 if isinstance(answer, KeyboardInterrupt) else 1)
                self.assertFalse(self.target.parent.exists())
        self.assertEqual(self.call('yes', interactive=False)[0], 1)
        self.assertFalse(self.target.parent.exists())

    def test_same_values_or_unknown_only_source_are_nonwriting_noops(self):
        self.source.write_text('{"credentials":{"token":"private"}}')
        self.assertIsNone(propose_import(self.target, self.source))
        self.assertEqual(self.call('yes', interactive=False)[0], 0)
        self.assertFalse(self.target.parent.exists())
        self.source.write_text('{"audio_quality":"192K"}')
        self.assertEqual(self.call('j')[0], 0)
        before = self.target.read_bytes()
        with patch('builtins.input', side_effect=AssertionError('no-op asked for consent')):
            self.assertIsNone(propose_import(self.target, self.source))
        self.assertEqual(self.target.read_bytes(), before)
        self.assertFalse(list(self.target.parent.glob('.songdl-config-backup-*')))

    def test_invalid_missing_oversized_same_source_and_invalid_target_are_rejected(self):
        for data in (b'not-json', b'[]', b'{"audio_quality":4}', b'x'*(1024*1024+1)):
            self.source.write_bytes(data)
            self.assertEqual(self.call('j')[0], 2)
            self.assertFalse(self.target.parent.exists())
        self.source.unlink()
        self.assertEqual(self.call('j')[0], 2)
        self.source.write_text('{"audio_quality":"192K"}')
        for source in ('', self.source):
            with self.assertRaises(ValueError):
                propose_import(self.source, source)
        self.target.parent.mkdir()
        self.target.write_bytes(b'preserve malformed target')
        self.assertEqual(self.call('j')[0], 2)
        self.assertEqual(self.target.read_bytes(), b'preserve malformed target')

    def test_source_and_target_changes_abort_without_overwriting_either(self):
        change = propose_import(self.target, self.source)
        self.source.write_text('{"audio_quality":"3"}')
        with self.assertRaisesRegex(OSError, 'Importquelle'):
            publish_change(change)
        self.assertFalse(self.target.parent.exists())
        change = propose_import(self.target, self.source)
        self.target.parent.mkdir()
        self.target.write_bytes(b'concurrent target')
        with self.assertRaises(OSError):
            publish_change(change)
        self.assertEqual(self.target.read_bytes(), b'concurrent target')

    def test_late_source_change_retains_target_backup_and_work_copy(self):
        self.target.parent.mkdir()
        original = b'{"audio_quality":"0"}'
        self.target.write_bytes(original)
        change = propose_import(self.target, self.source)
        def write(path, data, *args):
            write_exclusive(path, data, *args)
            self.source.write_text('{"audio_quality":"4"}')
        with patch('songdownloader.config_commands.write_exclusive', side_effect=write), self.assertRaises(OSError):
            publish_change(change)
        self.assertEqual(self.target.read_bytes(), original)
        self.assertEqual(change.backup.read_bytes(), original)
        self.assertTrue(change.work.is_file())
        self.assertEqual(json.loads(self.source.read_text())['audio_quality'], '4')

    def test_template_import_coupling_and_empty_values_keep_fallbacks(self):
        self.target.parent.mkdir()
        self.target.write_text('{"layout":"flat"}')
        self.source.write_text('{"path_template":"{artist}/{title}","output":"","tools":{"ffmpeg":""}}')
        self.assertEqual(self.call('j')[0], 0)
        data = json.loads(self.target.read_text())
        self.assertEqual(data['layout'], 'custom')
        self.assertEqual(data['output'], '')
        self.assertEqual(data['tools']['ffmpeg'], '')
        self.source.write_text('{"path_template":""}')
        self.assertEqual(self.call('j')[0], 0)
        self.assertNotIn('layout', json.loads(self.target.read_text()))

    def test_hardlink_alias_is_not_imported(self):
        self.target.parent.mkdir()
        os.link(self.source, self.target)
        with self.assertRaises(ValueError):
            propose_import(self.target, self.source)

    def test_linked_source_and_target_are_rejected_without_modifying_source(self):
        alias = self.root/'linked.json'
        try:
            alias.symlink_to(self.source)
        except OSError as exc:
            self.skipTest(f'Symlinks unavailable: {exc}')
        original = self.source.read_bytes()
        for target, source in ((self.target, alias), (alias, self.source)):
            with self.subTest(target=target), self.assertRaises(OSError):
                propose_import(target, source)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertFalse(self.target.parent.exists())

    def test_real_pipe_cannot_approve_import(self):
        script = Path(__file__).resolve().parents[1]/'songdl.py'
        result = subprocess.run([sys.executable, str(script), '--config', str(self.target), 'config', 'import', str(self.source)],
                                input='yes\n', capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(self.target.parent.exists())

    @unittest.skipUnless(os.name == 'nt', 'Native Windows console required')
    def test_real_console_import_and_rejection(self):
        script = self.root/'native.py'
        repository = Path(__file__).resolve().parents[1]
        from songdownloader.setup_windows import copy_application
        copied = self.root/'copied runtime'
        copy_application(repository, copied)
        script.write_text("import sys,builtins,json\nfrom pathlib import Path\nsys.path.insert(0,"+repr(str(repository))+")\nsys.path.insert(0,"+repr(str(copied))+")\n"
            "import songdownloader\nassert Path(songdownloader.__file__).resolve().parents[1]==Path("+repr(str(copied))+")\n"
            "from tests.terminal_console import Console\nfrom songdownloader.cli import main,interactive_terminal\n"
            "native=input\ndef answer(prompt):\n Console().type_line(sys.argv[4]);return native(prompt)\n"
            "builtins.input=answer\nassert interactive_terminal()\n"
            "code=main(['--config',sys.argv[2],'config','import',sys.argv[1]])\n"
            "Path(sys.argv[3]).write_text(str(code))\n", encoding='utf-8')
        for answer in ('n', 'j'):
            result = self.root/(answer+'.txt')
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
            with subprocess.Popen([sys.executable,str(script),str(self.source),str(self.target),str(result),answer], cwd=self.root,
                                  startupinfo=startup,creationflags=subprocess.CREATE_NEW_CONSOLE) as process:
                process.wait(timeout=20)
            self.assertEqual(process.returncode, 0)
            self.assertEqual(result.read_text(), '0' if answer == 'j' else '1')
            self.assertEqual(self.target.exists(), answer == 'j')
