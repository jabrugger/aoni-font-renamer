"""The undo journal must survive a killed process at any point of a run."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from fontTools.ttLib import TTCollection, TTFont

from aoni_font_renamer.manifest import (RunManifest, latest_pending_manifest, load_manifest,
                                        undo_manifest)
from aoni_font_renamer.rename import collect_files, main
from tests.test_rename import make_font

ROOT = Path(__file__).resolve().parents[1]
KILLED = 77

# Runs the real CLI and dies without cleanup at a chosen point.
KILLER = textwrap.dedent('''
    import os, sys
    from aoni_font_renamer import manifest, rename

    mode, number, arguments = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    calls = [0]

    def die_at(original, when, matches=lambda *a: True):
        def wrapper(*args, **kwargs):
            if not matches(*args):
                return original(*args, **kwargs)
            calls[0] += 1
            if calls[0] == number and when == 'before':
                os._exit(77)
            result = original(*args, **kwargs)
            if calls[0] == number:
                os._exit(77)
            return result
        return wrapper

    if mode in ('before-record', 'after-record'):
        manifest.RunManifest.record = die_at(manifest.RunManifest.record, mode.split('-')[0])
    elif mode == 'before-replace':  # BAK written, font not yet replaced
        os.replace = die_at(os.replace, 'before', lambda src, dst: str(dst).endswith('.ttf'))
    elif mode == 'before-extract-move':
        manifest.safe_move_exclusive = die_at(manifest.safe_move_exclusive, 'before')
    elif mode == 'after-undo-step':
        manifest._append = die_at(manifest._append, 'before')
    raise SystemExit(rename.main(arguments))
''')


def snapshot(folder):
    """Every user-visible file; temporary leftovers of a killed run are ignored."""
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in folder.rglob('*')
            if path.is_file() and not path.name.startswith('.aoni-tmp-')}


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name).resolve()
        self.folder = self.base / 'fonts'
        self.folder.mkdir()
        self.journal = self.base / 'aoni_manifest_1.json'

    def tearDown(self):
        self.temp.cleanup()

    def mixed_collection(self):
        """One of each operation: rename, normalize, duplicate, discard and extract."""
        make_font(self.folder / 'messy.ttf', ' Clean Me ')
        shutil.copy2(self.folder / 'messy.ttf', self.folder / 'zz_copy.ttf')
        (self.folder / 'empty.woff').touch()
        member = self.base / 'member.ttf'
        make_font(member, 'Member One')
        with TTFont(member) as font:
            collection = TTCollection()
            collection.fonts = [font]
            collection.save(self.folder / 'pack.ttc')
        member.unlink()
        return snapshot(self.folder)

    def arguments(self):
        return [str(self.folder), '--apply', '--normalize-internal', '--quarantine-invalid',
                '--manifest', str(self.journal)]

    def killed(self, mode, number, arguments):
        script = self.base / 'killer.py'
        script.write_text(KILLER, encoding='utf-8')
        done = subprocess.run([sys.executable, str(script), mode, str(number), *arguments],
                              cwd=ROOT, env={**__import__('os').environ, 'PYTHONPATH': str(ROOT)},
                              capture_output=True, timeout=60)
        self.assertIn(done.returncode, (0, KILLED), done.stderr.decode(errors='replace'))
        return done.returncode == KILLED

    def quiet(self, function, *args, **kwargs):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            return function(*args, **kwargs), output.getvalue()

    def assert_undo_restores(self, before):
        if not self.journal.exists():
            self.assertEqual(snapshot(self.folder), before)
            return
        (_, errors), output = self.quiet(undo_manifest, self.journal, apply=False)
        self.assertEqual(errors, 0, output)
        (_, errors), output = self.quiet(undo_manifest, self.journal, apply=True)
        self.assertEqual(errors, 0, output)
        self.assertEqual(snapshot(self.folder), before)
        self.assertFalse((self.folder / 'BAK').exists())
        self.assertFalse((self.folder / 'DESCARTADOS').exists())
        self.assertEqual(load_manifest(self.journal).pending(), [])

    def test_kill_before_or_after_any_record_can_be_undone(self):
        for mode in ('before-record', 'after-record'):
            for number in range(1, 20):
                with self.subTest(mode=mode, number=number):
                    shutil.rmtree(self.folder)
                    self.folder.mkdir()
                    self.journal.unlink(missing_ok=True)
                    before = self.mixed_collection()
                    killed = self.killed(mode, number, self.arguments())
                    self.assert_undo_restores(before)
                if not killed:
                    break
            # The run has every kind of operation, so several kill points were exercised.
            self.assertGreaterEqual(number, 6)
        self.assertEqual({entry['op'] for entry in load_manifest(self.journal).operations},
                         {'rename', 'normalize', 'duplicate', 'discard', 'extract'})

    def test_kill_inside_an_operation_can_be_undone(self):
        for mode in ('before-replace', 'before-extract-move'):
            with self.subTest(mode=mode):
                shutil.rmtree(self.folder)
                self.folder.mkdir()
                self.journal.unlink(missing_ok=True)
                before = self.mixed_collection()
                self.assertTrue(self.killed(mode, 1, self.arguments()))
                self.assert_undo_restores(before)

    def test_interrupted_undo_resumes(self):
        for number in range(1, 12):
            with self.subTest(number=number):
                shutil.rmtree(self.folder)
                self.folder.mkdir()
                self.journal.unlink(missing_ok=True)
                before = self.mixed_collection()
                self.assertEqual(self.quiet(main, self.arguments())[0], 0)
                killed = self.killed('after-undo-step', number, ['--undo', str(self.journal), '--apply'])
                self.assert_undo_restores(before)
            if not killed:
                break
        self.assertGreaterEqual(number, 5)

    def test_truncated_last_line_is_ignored_and_repaired(self):
        before = self.mixed_collection()
        self.assertEqual(self.quiet(main, self.arguments())[0], 0)
        with self.journal.open('ab') as stream:
            stream.write(b'{"op": "rename", "sou')
        self.assert_undo_restores(before)

    def test_failed_operation_is_withdrawn(self):
        make_font(self.folder / 'source.ttf')
        with patch.object(Path, 'rename', side_effect=PermissionError('locked')), \
             patch('os.link', side_effect=PermissionError('locked')):
            self.assertEqual(self.quiet(main, [str(self.folder), '--apply', '--manifest', str(self.journal)])[0], 1)
        self.assertEqual(load_manifest(self.journal).operations, [])
        self.assertIsNone(latest_pending_manifest(self.base))

    def test_nothing_changes_if_the_record_cannot_be_written(self):
        make_font(self.folder / 'source.ttf')
        before = snapshot(self.folder)
        with patch.object(RunManifest, 'record', side_effect=OSError('disk full')):
            self.assertEqual(self.quiet(main, [str(self.folder), '--apply', '--manifest', str(self.journal)])[0], 1)
        self.assertEqual(snapshot(self.folder), before)

    def test_preview_and_unchanged_runs_write_no_journal(self):
        make_font(self.folder / 'Test Regular.ttf')
        self.quiet(main, [str(self.folder), '--apply', '--manifest', str(self.journal)])
        self.assertFalse(self.journal.exists())

    def test_only_the_latest_run_is_offered(self):
        make_font(self.folder / 'one.ttf', 'One Font')
        self.quiet(main, [str(self.folder), '--apply', '--manifest', str(self.journal)])
        second = self.base / 'aoni_manifest_2.json'
        make_font(self.folder / 'two.ttf', 'Two Font')
        self.quiet(main, [str(self.folder), '--apply', '--manifest', str(second)])
        self.assertEqual(latest_pending_manifest(self.base).path, second)
        self.quiet(undo_manifest, second, apply=True)
        self.assertIsNone(latest_pending_manifest(self.base))
        self.assertIsNone(latest_pending_manifest(self.base / 'missing'))

    def test_manifest_from_earlier_builds_still_undoes(self):
        make_font(self.folder / 'source.ttf')
        before = snapshot(self.folder)
        self.quiet(main, [str(self.folder), '--apply', '--manifest', str(self.journal)])
        operations = load_manifest(self.journal).operations
        self.journal.write_text(json.dumps({'schema_version': 1, 'operations': operations}, indent=2), encoding='utf-8')
        (_, errors), output = self.quiet(undo_manifest, self.journal, apply=True)
        self.assertEqual(errors, 0, output)
        self.assertEqual(snapshot(self.folder), before)


class CollectFilesTests(unittest.TestCase):
    def test_folders_above_the_chosen_one_exclude_nothing(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary).resolve()
            for parent in ('bak', 'DESCARTADOS', '.hidden'):
                with self.subTest(parent=parent):
                    chosen = base / parent / 'fonts'
                    for relative in ('a.ttf', 'BAK/b.ttf', 'DESCARTADOS/c.ttf', '.cache/d.ttf'):
                        (chosen / relative).parent.mkdir(parents=True, exist_ok=True)
                        make_font(chosen / relative)
                    self.assertEqual(collect_files([chosen]), [chosen / 'a.ttf'])
                    self.assertEqual(collect_files([chosen / 'a.ttf']), [chosen / 'a.ttf'])
                    self.assertEqual(collect_files([chosen / 'BAK']), [])
                    self.assertEqual(collect_files([chosen / 'BAK' / 'b.ttf']), [])
            # A hidden folder chosen on purpose, such as ~/.fonts, is processed.
            make_font(base / '.hidden' / 'e.ttf')
            self.assertIn(base / '.hidden' / 'e.ttf', collect_files([base / '.hidden'], recursive=False))


if __name__ == '__main__':
    unittest.main()
