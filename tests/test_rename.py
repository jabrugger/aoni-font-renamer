import contextlib
import io
import logging
import os
import struct
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont
from aoni_font_renamer.rename import (Renamer, clean_name, collect_files,
                                      filename_stem, get_font_name, main)
from aoni_font_renamer.rename import normalize_internal_names, normalize_retained_names, FileDates


def make_font(path, name='Test Regular', width=500):
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(['.notdef'])
    fb.setupCharacterMap({})
    fb.setupGlyf({'.notdef': TTGlyphPen(None).glyph()})
    fb.setupHorizontalMetrics({'.notdef': (width, 0)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({'familyName': name, 'styleName': 'Regular',
                      'fullName': name, 'psName': 'Test-Regular'})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200,
               usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.save(path)


class RenameTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.log = io.StringIO()
        self.redirect = contextlib.redirect_stdout(self.log)
        self.redirect.__enter__()

    def tearDown(self):
        self.redirect.__exit__(None, None, None)
        self.temp.cleanup()

    def run_renamer(self, apply=True, **kwargs):
        engine = Renamer(apply=apply, **kwargs)
        engine.process(collect_files([self.folder]))
        self.assertEqual(engine.errors, 0, self.log.getvalue())
        return engine

    def test_malformed_name_warning_identifies_source(self):
        path = self.folder / 'malformed.ttf'
        make_font(path)
        data = bytearray(path.read_bytes())
        with TTFont(path, lazy=True) as font:
            offset = font.reader.tables['name'].offset
        # Corrupt the first record's string length; other names remain usable.
        struct.pack_into('>H', data, offset + 6 + 8, 65535)
        path.write_bytes(data)
        errors = io.StringIO()
        logger = logging.getLogger('fontTools')
        previous = (logger.handlers[:], logger.level, logger.propagate)
        with contextlib.redirect_stderr(errors):
            engine = self.run_renamer(apply=False)
        self.assertEqual(engine.errors, 0)
        self.assertIn('skipping malformed name record #0', errors.getvalue())
        self.assertIn(f'FILE: {path.resolve()}', errors.getvalue())
        self.assertEqual(errors.getvalue().count('skipping malformed name record #0'), 1)
        self.assertEqual((logger.handlers, logger.level, logger.propagate), previous)
        self.assertEqual(path.read_bytes(), bytes(data))

    def historic_dates(self, path):
        dates = FileDates(946684800123456700, 978307200765432100,
                          915148800345678900 if os.name == 'nt' else None)
        dates.restore(path)
        return FileDates.capture(path)

    def assert_original_dates(self, path, dates):
        current = FileDates.capture(path)
        self.assertEqual(current.modified_ns, dates.modified_ns)
        self.assertEqual(current.created_ns, dates.created_ns)

    def test_rename_preserves_original_file_dates(self):
        path = self.folder/'old.ttf'
        make_font(path)
        dates = self.historic_dates(path)
        self.run_renamer()
        self.assert_original_dates(self.folder/'Test Regular.ttf',dates)

    def test_internal_normalization_preserves_dates_and_backup_dates(self):
        path = self.folder/'old.ttf'
        make_font(path, ' Test Regular ')
        with TTFont(path, recalcTimestamp=False) as font:
            head_dates = font['head'].created, font['head'].modified
        dates = self.historic_dates(path)
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine),1)
        target = self.folder/'Test Regular.ttf'
        self.assert_original_dates(target,dates)
        self.assert_original_dates(self.folder/'BAK'/'Test Regular.ttf.original.bak',dates)
        with TTFont(target) as font:
            self.assertEqual((font['head'].created,font['head'].modified),head_dates)

    def test_extracted_fonts_inherit_collection_dates(self):
        member = self.folder/'member.ttf'
        make_font(member)
        source = self.folder/'collection.ttc'
        collection=TTCollection()
        collection.fonts=[TTFont(member)]
        collection.save(source)
        collection.close()
        member.unlink()
        dates=self.historic_dates(source)
        self.run_renamer()
        self.assert_original_dates(source,dates)
        self.assert_original_dates(self.folder/'Test Regular.ttf',dates)

    def test_date_restore_failure_keeps_original_font(self):
        path=self.folder/'old.ttf'
        make_font(path,' Test Regular ')
        engine=self.run_renamer()
        target=self.folder/'Test Regular.ttf'
        before=target.read_bytes()
        with patch.object(FileDates,'restore',side_effect=OSError('date restoration failed')):
            self.assertEqual(normalize_retained_names(engine),0)
        self.assertEqual(target.read_bytes(),before)
        self.assertEqual(engine.errors,1)

    def test_normalization_warning_identifies_retained_font(self):
        path = self.folder / 'Test Regular.ttf'
        make_font(path)
        engine = self.run_renamer(apply=False)
        errors = io.StringIO()
        def diagnostic(font):
            logging.getLogger('fontTools.ttLib.tables._n_a_m_e').warning('Name diagnostic')
            return []
        with contextlib.redirect_stderr(errors), patch('aoni_font_renamer.rename.normalize_internal_names', side_effect=diagnostic):
            normalize_retained_names(engine)
        self.assertIn('Name diagnostic', errors.getvalue())
        self.assertIn(f'FILE: {path.resolve()}', errors.getvalue())

    def test_log_captures_unicode_console_and_diagnostics_and_appends(self):
        path = self.folder / 'source.ttf'
        make_font(path, '黑体')
        logfile = self.folder / 'session.log'
        logfile.write_text('PREVIOUS SESSION\n', encoding='utf-8')
        errors = io.StringIO()
        from aoni_font_renamer.rename import get_font_name as original_name
        def diagnostic(font):
            logging.getLogger('fontTools.ttLib').warning('Diagnostic 中文')
            return original_name(font)
        before = path.read_bytes()
        with contextlib.redirect_stderr(errors), patch('aoni_font_renamer.rename.get_font_name', side_effect=diagnostic):
            self.assertEqual(main([str(path), '--log', str(logfile)]), 0)
        log = logfile.read_text(encoding='utf-8')
        self.assertTrue(log.startswith('PREVIOUS SESSION\n'))
        for expected in ('=== START ', '=== END ', 'RENAME:', '黑体', 'Diagnostic 中文', f'FILE: {path.resolve()}', 'EXIT STATUS: 0'):
            self.assertIn(expected, log)
        self.assertIn('Diagnostic 中文', errors.getvalue())
        self.assertIn('RENAME:', self.log.getvalue())
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(main([str(path), '--log', str(logfile)]), 0)
        self.assertEqual(logfile.read_text(encoding='utf-8').count('=== START '), 2)

    def test_unwritable_log_stops_before_font_changes(self):
        path = self.folder / 'source.ttf'
        make_font(path)
        before = path.read_bytes()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([str(path), '--apply', '--log', str(self.folder/'absent'/'session.log')])
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((self.folder/'Test Regular.ttf').exists())

    def test_log_rejects_font_path_without_modifying_it(self):
        path = self.folder / 'source.ttf'
        make_font(path)
        before = path.read_bytes()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([str(path), '--apply', '--log', str(path)])
        self.assertEqual(path.read_bytes(), before)

    def test_log_records_input_errors_and_closes_session(self):
        logfile = self.folder / 'session.log'
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([str(self.folder/'absent'), '--log', str(logfile)])
        log = logfile.read_text(encoding='utf-8')
        self.assertIn('error:', log)
        self.assertIn('=== END ', log)
        self.assertIn('FAILED: SystemExit', log)

    def test_backup_folder_is_skipped_even_with_font_extensions(self):
        make_font(self.folder / 'source.ttf')
        folder = self.folder / 'bak'
        folder.mkdir()
        make_font(folder / 'original.ttf')
        self.assertEqual(collect_files([self.folder]), [(self.folder / 'source.ttf').resolve()])
        self.assertEqual(collect_files([folder]), [])

    def test_existing_backup_in_bak_blocks_normalization(self):
        path = self.folder / 'Test.ttf'
        make_font(path, ' Test ')
        original = path.read_bytes()
        folder = self.folder / 'BAK'
        folder.mkdir()
        backup = folder / 'Test.ttf.original.bak'
        backup.write_bytes(b'previous backup')
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 0)
        self.assertEqual(engine.errors, 1)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(backup.read_bytes(), b'previous backup')

    def test_log_without_path_uses_dated_file_in_current_folder(self):
        from datetime import datetime
        path = self.folder / 'source.ttf'
        make_font(path)
        old_directory = Path.cwd()
        try:
            os.chdir(self.folder)
            expected = self.folder / f'aoni_font_renamer[{datetime.now().astimezone().date().isoformat()}].log'
            self.assertEqual(main([str(path), '--log']), 0)
            self.assertTrue(expected.is_file())
            self.assertIn('RENAME:', expected.read_text(encoding='utf-8'))
            self.assertEqual(main([str(path), '--log']), 0)
            self.assertEqual(expected.read_text(encoding='utf-8').count('=== START '), 2)
        finally:
            os.chdir(old_directory)

    def test_omitting_log_does_not_create_logfile(self):
        path = self.folder / 'source.ttf'
        make_font(path)
        old_directory = Path.cwd()
        try:
            os.chdir(self.folder)
            self.assertEqual(main([str(path)]), 0)
            self.assertEqual(list(self.folder.glob('*.log')), [])
        finally:
            os.chdir(old_directory)

    def test_log_timestamps_every_line_with_fragmented_writes(self):
        from aoni_font_renamer.rename import text_log
        logfile, console, errors = io.StringIO(), io.StringIO(), io.StringIO()
        stamp = '2026-10-05 15:23:04.123'
        with contextlib.redirect_stdout(console), contextlib.redirect_stderr(errors), patch('aoni_font_renamer.logging_utils.local_timestamp', return_value=stamp):
            with text_log(logfile, ['--log']):
                print('RENAME:\n  CURRENT: old.ttf\n  NEW: new.ttf')
                print('WARNING: malformed name', file=__import__('sys').stderr)
                print('fragment', end='')
                print('ed line')
        lines = logfile.getvalue().splitlines()
        self.assertTrue(all(line.startswith(f'[{stamp}] ') for line in lines))
        self.assertIn(f'[{stamp}] fragmented line', lines)
        self.assertIn(f'[{stamp}] WARNING: malformed name', lines)
        self.assertIn(f'[{stamp}]   NEW: new.ttf', lines)
        self.assertNotIn(f'[{stamp}]', console.getvalue())
        self.assertEqual(errors.getvalue(), 'WARNING: malformed name\n')

    def test_timestamp_uses_machine_local_time_without_timezone_label(self):
        from datetime import datetime
        from aoni_font_renamer.rename import local_timestamp
        local = datetime(2026, 10, 5, 9, 12, 34, 567000)
        with patch('aoni_font_renamer.logging_utils.datetime') as clock:
            clock.now.return_value = local
            self.assertEqual(local_timestamp(), '2026-10-05 09:12:34.567')
            clock.now.assert_called_once_with()

    def test_mislabeled_japanese_mac_bytes_preserved(self):
        from fontTools.ttLib.tables._n_a_m_e import NameRecord
        path = self.folder / 'japanese.ttf'
        make_font(path, 'Japanese')
        native = 'ＦＡ ポップＢ'
        raw = native.encode('shift_jis')
        with TTFont(path, recalcTimestamp=False) as font:
            font['name'].names = []
            for name_id in (1, 4):
                record = NameRecord()
                record.nameID, record.platformID, record.platEncID, record.langID = name_id, 1, 0, 11
                record.string = raw
                font['name'].names.append(record)
                font['name'].setName(native, name_id, 3, 1, 0x0411)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(normalize_internal_names(font), [])
            stream = io.BytesIO()
            font.save(stream)
        with TTFont(io.BytesIO(stream.getvalue())) as font:
            for record in font['name'].names:
                if record.platformID == 1:
                    self.assertEqual(record.toBytes(), raw)
                    self.assertEqual(record.toBytes().decode('shift_jis'), native)

    def padded_name_font(self, padding=b'\x00' * 168):
        from fontTools.ttLib.tables.DefaultTable import DefaultTable
        path = self.folder / 'Test.ttf'
        make_font(path, 'Test')
        with TTFont(path, recalcTimestamp=False) as font:
            raw = font.getTableData('name')
            version, count, offset = struct.unpack('>HHH', raw[:6])
            table = DefaultTable('name')
            table.data = struct.pack('>HHH', version, count, offset + len(padding)) + raw[6:offset] + padding + raw[offset:]
            font['name'] = table
            font.save(path)
        return path

    def test_zero_name_padding_compacted_with_backup_and_unchanged_font_data(self):
        path = self.padded_name_font()
        original = path.read_bytes()
        with TTFont(path) as font:
            names = [(n.nameID, n.platformID, n.platEncID, n.langID, n.toBytes()) for n in font['name'].names]
            tables = {tag: font.getTableData(tag) for tag in font.keys() if tag not in {'GlyphOrder', 'head', 'name', 'DSIG'}}
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 1)
        self.assertEqual((self.folder/'BAK'/'Test.ttf.original.bak').read_bytes(), original)
        with TTFont(path) as font:
            version, count, offset = struct.unpack('>HHH', font.reader['name'][:6])
            self.assertEqual(offset, 6 + 12 * count)
            self.assertEqual([(n.nameID, n.platformID, n.platEncID, n.langID, n.toBytes()) for n in font['name'].names], names)
            for tag, data in tables.items():
                self.assertEqual(font.getTableData(tag), data)
        self.assertEqual(normalize_retained_names(self.run_renamer()), 0)

    def test_nonzero_name_gap_preserved(self):
        path = self.padded_name_font(b'unknown extra data')
        original = path.read_bytes()
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 0)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.folder/'BAK').exists())

    def test_padding_compaction_preview_does_not_modify_font(self):
        path = self.padded_name_font()
        original = path.read_bytes()
        engine = self.run_renamer(apply=False)
        self.assertEqual(normalize_retained_names(engine), 1)
        self.assertIn('TABLE name.layout', self.log.getvalue())
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.folder/'BAK').exists())

    def broken_styles(self, path, ids=(2, 17)):
        font = TTFont(path, recalcTimestamp=False)
        font['name'].names = [r for r in font['name'].names if r.nameID not in ids]
        for name_id in ids:
            font['name'].setName('?', name_id, 3, 1, 0x0409)
        return font

    def test_unknown_style_recovers_valid_matching_record(self):
        path = self.folder/'Test.ttf'
        make_font(path)
        with self.broken_styles(path) as font:
            font['name'].setName('Bold', 2, 1, 0, 0)
            normalize_internal_names(font)
            self.assertEqual(font['name'].getName(2, 3, 1, 0x0409).toUnicode(), 'Bold')

    def test_unknown_styles_recover_consistent_bold_italic_metadata(self):
        path = self.folder/'Test.ttf'
        make_font(path, 'Test Bold Italic')
        with self.broken_styles(path) as font:
            font['OS/2'].fsSelection = 33
            font['OS/2'].usWeightClass = 700
            font['head'].macStyle = 3
            font['name'].removeNames(nameID=6)
            font['name'].setName('Test-BoldItalic', 6, 3, 1, 0x0409)
            normalize_internal_names(font)
            for name_id in (2, 17):
                self.assertEqual(font['name'].getName(name_id, 3, 1, 0x0409).toUnicode(), 'Bold Italic')
            self.assertIn('consistent', self.log.getvalue())
            self.assertEqual(normalize_internal_names(font), [])

    def test_unknown_style_with_conflicting_flags_uses_unknown(self):
        path = self.folder/'Test.ttf'
        make_font(path)
        with self.broken_styles(path) as font:
            font['OS/2'].fsSelection = 32
            font['head'].macStyle = 0
            normalize_internal_names(font)
            for name_id in (2, 17):
                self.assertEqual(font['name'].getName(name_id, 3, 1, 0x0409).toUnicode(), 'Unknown')
            self.assertEqual(normalize_internal_names(font), [])

    def test_unknown_typographic_style_rejects_conflicting_name_suffix(self):
        path = self.folder/'Test.ttf'
        make_font(path, 'Test Light')
        with self.broken_styles(path) as font:
            font['OS/2'].fsSelection = 64
            font['head'].macStyle = 0
            font['OS/2'].usWeightClass = 400
            normalize_internal_names(font)
            self.assertEqual(font['name'].getName(17, 3, 1, 0x0409).toUnicode(), 'Unknown')

    def test_unknown_styles_do_not_block_other_normalization(self):
        path = self.folder/'Test.ttf'
        make_font(path, ' Test ')
        with self.broken_styles(path) as font:
            font['OS/2'].fsSelection = 32
            font['head'].macStyle = 0
            font.save(path)
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 1)
        self.assertEqual(engine.errors, 0)
        with TTFont(self.folder/'Test.ttf') as font:
            self.assertEqual(font['name'].getName(4, 3, 1, 0x0409).toUnicode(), 'Test')
            self.assertEqual(font['name'].getName(2, 3, 1, 0x0409).toUnicode(), 'Unknown')

    def test_provenance_memory_does_not_grow_with_input_font_bytes(self):
        import tracemalloc
        engine = Renamer()
        was_tracing = tracemalloc.is_tracing()
        if not was_tracing:
            tracemalloc.start()
        baseline = tracemalloc.get_traced_memory()[0]
        try:
            # 32 MiB of distinct inputs: retaining each input reproduces the leak.
            for index in range(128):
                data = index.to_bytes(4, 'big') * 65536
                self.assertIs(engine.original_before_normalization(self.folder/f'{index}.ttf', data), data)
            retained = tracemalloc.get_traced_memory()[0] - baseline
            self.assertLess(retained, 2 * 1024 * 1024)
        finally:
            if not was_tracing:
                tracemalloc.stop()

    def test_provenance_after_cache_eviction_preserves_normalized_identity(self):
        path = self.folder/'Test.ttf'
        make_font(path, ' Test ')
        original = path.read_bytes()
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 1)
        target = self.folder/'Test.ttf'
        normalized = target.read_bytes()
        self.assertEqual(engine.original_before_normalization(target, normalized), original)
        for index in range(100):
            engine.original_before_normalization(self.folder/f'other-{index}.ttf', str(index).encode())
        self.assertEqual(engine.original_before_normalization(target, normalized), original)
        self.assertNotEqual(original, normalized)

    def test_cancellation_between_fonts_preserves_remaining_files(self):
        first, second = self.folder/'a.ttf', self.folder/'b.ttf'
        make_font(first, 'First')
        make_font(second, 'Second')
        original = second.read_bytes()
        engine = Renamer(apply=True, cancel_requested=lambda: (self.folder/'First.ttf').exists())
        engine.process([first, second])
        self.assertTrue(engine.cancelled)
        self.assertEqual(engine.changed, 1)
        self.assertEqual(second.read_bytes(), original)

    def test_cli_cancel_file_stops_before_changes_and_records_status(self):
        source = self.folder/'a.ttf'
        make_font(source)
        original = source.read_bytes()
        cancel = self.folder/'cancel.flag'
        cancel.touch()
        log = self.folder/'session.log'
        self.assertEqual(main([str(source), '--apply', '--normalize-internal', '--cancel-file', str(cancel), '--log', str(log)]), 130)
        self.assertEqual(source.read_bytes(), original)
        self.assertIn('CANCELLED', log.read_text(encoding='utf-8'))
        self.assertIn('EXIT STATUS: 130', log.read_text(encoding='utf-8'))

    def test_invalid_windows_chars(self):
        source = self.folder / 'original.ttf'
        make_font(source, '*Antique Olive Bd.C.')
        before = source.read_bytes()
        self.run_renamer()
        self.assertEqual((self.folder / '-Antique Olive Bd.C.ttf').read_bytes(), before)

    def test_manicule_prefix_removed_from_filename_and_display_names(self):
        source = self.folder / '☞Test.ttf'
        make_font(source, ' ☞☞ Test ')
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 1)
        target = self.folder / 'Test.ttf'
        self.assertTrue(target.exists())
        with TTFont(target) as font:
            self.assertEqual(get_font_name(font), 'Test')
        self.assertTrue((target.parent / 'BAK' / (target.name + '.original.bak')).exists())

    def test_manicule_inside_name_and_symbol_only_name_preserved(self):
        self.assertEqual(clean_name('Symbol ☞ Font'), 'Symbol ☞ Font')
        self.assertEqual(clean_name('☞'), '☞')

    def test_cff_manicule_and_marker_only_style_cleaned(self):
        self.test_otf_extension_is_preserved()
        source = self.folder / 'OpenType Test.otf'
        with TTFont(source, recalcTimestamp=False) as font:
            font['name'].setName('☞', 2, 3, 1, 0x0409)
            font['name'].setName('☞OpenType Test', 4, 3, 1, 0x0409)
            font['CFF '].cff.topDictIndex[0].FullName = '\u00e2\u0098\u009eOpenType Test'
            font.save(source)
        before = source.read_bytes()
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 1)
        with TTFont(source) as font:
            self.assertEqual(font['name'].getName(2, 3, 1, 0x0409).toUnicode(), 'Regular')
            self.assertEqual(get_font_name(font), 'OpenType Test')
            self.assertEqual(font['CFF '].cff.topDictIndex[0].FullName, 'OpenType Test')
        self.assertEqual((source.parent / 'BAK' / (source.name + '.original.bak')).read_bytes(), before)
        self.assertEqual(normalize_retained_names(self.run_renamer()), 0)

    def test_windows_symbol_name_preferred_over_mac_placeholder(self):
        source = self.folder / 'Another Dingbat Font JL.ttf'
        make_font(source, 'New')
        with TTFont(source, recalcTimestamp=False) as font:
            for name_id in (1, 4, 6):
                font['name'].removeNames(nameID=name_id, platformID=3)
                font['name'].setName('Another Dingbat Font JL', name_id, 3, 0, 0x0409)
            font.save(source)
        engine = self.run_renamer()
        self.assertEqual(engine.changed, 0)
        self.assertTrue(source.exists())

    def test_placeholder_record_falls_back_to_valid_name(self):
        source = self.folder / 'a.ttf'
        make_font(source, 'Babylon5')
        with TTFont(source, recalcTimestamp=False) as font:
            for name_id in (1, 2, 4, 6):
                font['name'].setName('????', name_id, 1, 0, 0)
            font.save(source)
        engine = self.run_renamer()
        self.assertTrue((self.folder / 'Babylon5.ttf').exists())
        self.assertEqual(normalize_retained_names(engine), 1)
        self.assertEqual(engine.errors, 0)

    def test_empty_optional_style_is_preserved(self):
        source = self.folder / 'a.ttf'
        make_font(source, 'Test')
        with TTFont(source) as font:
            for record in font['name'].names:
                if record.nameID == 2:
                    record.string = b''
            self.assertEqual(normalize_internal_names(font), [])
            self.assertTrue(all(r.toBytes() == b'' for r in font['name'].names if r.nameID == 2))

    def test_undecodable_record_preserved_while_valid_names_cleaned(self):
        source = self.folder / 'a.ttf'
        make_font(source, ' Test ')
        with TTFont(source) as font:
            font['name'].setName(b'odd', 4, 0, 0, 0)
            with contextlib.redirect_stderr(io.StringIO()):
                changes = normalize_internal_names(font)
            self.assertTrue(changes)
            self.assertEqual(font['name'].getName(4, 0, 0, 0).toBytes(), b'odd')

    def test_internal_preview_apply_backup_and_idempotence(self):
        source = self.folder / 'original.ttf'
        make_font(source, '  *Test   Font? ')
        original = source.read_bytes()
        preview = self.run_renamer(apply=False)
        self.assertEqual(normalize_retained_names(preview), 1)
        self.assertEqual(source.read_bytes(), original)
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 1)
        target = self.folder / '-Test Font-.ttf'
        self.assertEqual((self.folder / 'BAK' / '-Test Font-.ttf.original.bak').read_bytes(), original)
        with TTFont(target) as font:
            self.assertEqual(get_font_name(font), '*Test Font?')
            self.assertEqual(font['name'].getDebugName(6), 'Test-Regular')
            self.assertEqual(normalize_internal_names(font), [])
        self.assertEqual(normalize_retained_names(self.run_renamer()), 0)

    def test_internal_cleanup_does_not_merge_distinct_originals(self):
        make_font(self.folder / 'a.ttf', ' *Test')
        make_font(self.folder / 'b.ttf', 'Test')
        engine = self.run_renamer()
        normalize_retained_names(engine)
        self.assertEqual(len(list(self.folder.glob('*.ttf'))), 2)
        self.assertEqual(engine.duplicates, 0)

    def test_internal_punctuation_only_preserved(self):
        source = self.folder / 'a.ttf'
        make_font(source, '*?')
        with TTFont(source) as font:
            before = [r.toBytes() for r in font['name'].names]
            self.assertEqual(normalize_internal_names(font), [])
            self.assertEqual(before, [r.toBytes() for r in font['name'].names])

    def test_internal_punctuation_and_portable_filename_are_separate(self):
        source = self.folder / 'original.ttf'
        make_font(source, ' 1:4 ')
        before = source.read_bytes()
        preview = self.run_renamer(apply=False)
        self.assertEqual(normalize_retained_names(preview), 1)
        self.assertEqual(source.read_bytes(), before)
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 1)
        target = self.folder / '1-4.ttf'
        with TTFont(target) as font:
            self.assertEqual(get_font_name(font), '1:4')
            self.assertEqual(normalize_internal_names(font), [])
        self.assertEqual((self.folder / 'BAK' / '1-4.ttf.original.bak').read_bytes(), before)
        self.assertEqual(self.run_renamer().changed, 0)

    def test_internal_valid_punctuation_is_preserved(self):
        source = self.folder / 'original.ttf'
        value = 'Font: A/B? * <Test> "Quoted" | Back\\Slash.'
        make_font(source, value)
        with TTFont(source) as font:
            self.assertEqual(normalize_internal_names(font), [])
            self.assertEqual(get_font_name(font), value)
        self.assertEqual(clean_name(value), 'Font- A-B- - -Test- -Quoted- - Back-Slash')

    def make_webfont(self, path, flavor, name=' Web: Test ', cff=False):
        if cff:
            self.test_otf_extension_is_preserved()
            source = self.folder / 'OpenType Test.otf'
        else:
            source = self.folder / 'desktop.ttf'
            make_font(source, name)
        with TTFont(source, recalcTimestamp=False) as font:
            if cff:
                for name_id in (1, 4):
                    font['name'].setName(name, name_id, 3, 1, 0x0409)
            font.flavor = flavor
            from fontTools.ttLib.sfnt import WOFFFlavorData
            from fontTools.ttLib.woff2 import WOFF2FlavorData
            font.flavorData = WOFF2FlavorData() if flavor == 'woff2' else WOFFFlavorData()
            font.flavorData.metaData = b'<metadata version="1.0"><uniqueid id="test"/></metadata>'
            font.flavorData.privData = b'private-test-data'
            font.save(path)
        source.unlink()

    def test_webfont_preview_apply_format_metadata_backup_dates_and_idempotence(self):
        for flavor in ('woff', 'woff2'):
            for cff in (False, True):
                with self.subTest(flavor=flavor, cff=cff):
                    folder = self.folder / (flavor + ('-cff' if cff else '-ttf'))
                    folder.mkdir()
                    source = folder / ('original.' + flavor)
                    self.make_webfont(source, flavor, cff=cff)
                    dates = self.historic_dates(source)
                    original = source.read_bytes()
                    preview = Renamer()
                    preview.process(collect_files([folder]))
                    self.assertEqual(preview.errors, 0)
                    self.assertEqual(normalize_retained_names(preview), 1)
                    self.assertEqual(source.read_bytes(), original)
                    engine = Renamer(apply=True)
                    engine.process(collect_files([folder]))
                    self.assertEqual(normalize_retained_names(engine), 1)
                    self.assertEqual(engine.errors, 0)
                    target = folder / ('Web- Test.' + flavor)
                    self.assert_original_dates(target, dates)
                    backup = folder / 'BAK' / (target.name + '.original.bak')
                    self.assertEqual(backup.read_bytes(), original)
                    self.assert_original_dates(backup, dates)
                    with TTFont(target) as font:
                        self.assertEqual(font.flavor, flavor)
                        self.assertEqual(font.sfntVersion, 'OTTO' if cff else '\x00\x01\x00\x00')
                        self.assertEqual(font['name'].getName(4, 3, 1, 0x0409).toUnicode(), 'Web: Test')
                        self.assertIn(b'uniqueid', font.flavorData.metaData)
                        self.assertEqual(font.flavorData.privData, b'private-test-data')
                        self.assertEqual(normalize_internal_names(font), [])
                    second = Renamer(apply=True)
                    second.process(collect_files([folder]))
                    self.assertEqual(second.changed, 0)
                    self.assertEqual(normalize_retained_names(second), 0)

    def test_webfont_exact_duplicates_removed_but_desktop_font_retained(self):
        for flavor in ('woff', 'woff2'):
            folder = self.folder / flavor
            folder.mkdir()
            source = folder / ('a.' + flavor)
            self.make_webfont(source, flavor, name='Same')
            shutil.copyfile(source, folder / ('b.' + flavor))
            make_font(folder / 'desktop.ttf', 'Same')
            engine = Renamer(apply=True)
            engine.process(collect_files([folder]))
            self.assertEqual(engine.errors, 0)
            self.assertEqual(engine.duplicates, 1)
            self.assertTrue((folder / 'Same.ttf').is_file())
            self.assertTrue((folder / ('Same.' + flavor)).is_file())

    def test_malformed_webfont_kept_and_reported(self):
        for flavor in ('woff', 'woff2'):
            source = self.folder / ('bad.' + flavor)
            source.write_bytes(b'not a font')
            engine = Renamer(apply=True)
            engine.process(collect_files([source]))
            self.assertEqual(engine.errors, 1)
            self.assertEqual(source.read_bytes(), b'not a font')

    def test_discard_empty_and_bad_signature_preview_then_apply_preserves_dates(self):
        for name, data in [('empty.woff', b''), ('wrong.otf', b'not a font')]:
            source = self.folder / name
            source.write_bytes(data)
            dates = self.historic_dates(source)
            preview = Renamer(quarantine_invalid=True)
            preview.process(collect_files([source]))
            self.assertEqual(preview.quarantined, 1)
            self.assertEqual(source.read_bytes(), data)
            self.assertFalse((self.folder / 'DESCARTADOS').exists()) if name == 'empty.woff' else None
            engine = Renamer(apply=True, quarantine_invalid=True)
            engine.process(collect_files([source]))
            self.assertEqual(engine.errors, 0)
            target = self.folder / 'DESCARTADOS' / name
            self.assertEqual(target.read_bytes(), data)
            self.assert_original_dates(target, dates)
            self.assertFalse(source.exists())
            self.assertEqual(normalize_retained_names(engine), 0)
        self.assertEqual(collect_files([self.folder]), [])

    def test_discard_keeps_recognizable_but_damaged_fonts_and_avoids_overwrite(self):
        source = self.folder / 'bad.ttf'
        source.write_bytes(b'\x00\x01\x00\x00broken')
        engine = Renamer(apply=True, quarantine_invalid=True)
        engine.process([source])
        self.assertEqual(engine.quarantined, 0)
        self.assertEqual(engine.errors, 1)
        self.assertTrue(source.exists())
        discarded = self.folder / 'DESCARTADOS'
        discarded.mkdir()
        (discarded / 'empty.woff').write_bytes(b'old')
        empty = self.folder / 'empty.woff'
        empty.touch()
        engine.process([empty])
        self.assertEqual((discarded / 'empty.woff').read_bytes(), b'old')
        self.assertEqual((discarded / 'empty (2).woff').read_bytes(), b'')

    def test_damaged_name_table_not_reserialized_after_records_are_dropped(self):
        source = self.folder / 'original.ttf'
        make_font(source, ' Test ')
        data = bytearray(source.read_bytes())
        with TTFont(source, lazy=True) as font:
            offset = font.reader.tables['name'].offset
        struct.pack_into('>H', data, offset + 6 + 8, 65535)
        source.write_bytes(data)
        engine = self.run_renamer()
        diagnostics = io.StringIO()
        with contextlib.redirect_stderr(diagnostics):
            self.assertEqual(normalize_retained_names(engine), 0)
        self.assertIn('Damaged name table preserved', diagnostics.getvalue())
        self.assertEqual((self.folder / 'Test.ttf').read_bytes(), bytes(data))

    def damaged_mac_directory(self, source, conflict=False, native=False):
        make_font(source, 'Test')
        values = ['Copyright Test', '字体' if native else 'Test', 'Regular', 'Unique Test',
                  'Test', 'Version 1.0', 'Test-Regular']
        with TTFont(source, recalcTimestamp=False) as font:
            font['name'].names = []
            for name_id, value in enumerate(values):
                font['name'].setName(value if not native else ('Test' if name_id == 1 else value), name_id, 1, 0, 0)
                font['name'].setName(value, name_id, 3, 1, 0x0409)
            if conflict:
                font['name'].setName('Other', 4, 1, 0, 0)
            font.save(source)
        data = bytearray(source.read_bytes())
        with TTFont(source, lazy=True) as font:
            offset = font.reader.tables['name'].offset
        payload = b' trademark of H. Berthold AG. '
        data[offset+6:offset+6+len(payload)] = payload
        source.write_bytes(data)
        return bytes(data)

    def test_mac_directory_rebuilt_from_matching_windows_group(self):
        source = self.folder / 'original.ttf'
        original = self.damaged_mac_directory(source)
        preview = self.run_renamer(apply=False)
        self.assertEqual(normalize_retained_names(preview), 1)
        self.assertEqual(source.read_bytes(), original)
        with TTFont(source, lazy=True) as font:
            tables = {tag: font.reader[tag] for tag in font.reader.keys() if tag not in {'name', 'head'}}
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 1)
        target = self.folder / 'Test.ttf'
        with TTFont(target, lazy=True) as font:
            for name_id in range(7):
                self.assertEqual(font['name'].getName(name_id, 1, 0, 0).toUnicode(),
                                 font['name'].getName(name_id, 3, 1, 0x0409).toUnicode())
            self.assertEqual(normalize_internal_names(font), [])
            self.assertEqual(tables, {tag: font.reader[tag] for tag in tables})
        self.assertEqual((self.folder / 'BAK' / 'Test.ttf.original.bak').read_bytes(), original)

    def test_mac_directory_recovery_rejects_conflicts_and_unencodable_source(self):
        for conflict, native in [(True, False), (False, True)]:
            source = self.folder / 'original.ttf'
            original = self.damaged_mac_directory(source, conflict, native)
            with TTFont(source) as font:
                with self.assertLogs('fontTools', level='WARNING'):
                    self.assertEqual(normalize_internal_names(font), [])
            self.assertEqual(source.read_bytes(), original)

    def test_reserved_and_empty_names(self):
        for value in ('CON', 'con.txt', 'NUL', 'LPT1', 'COM¹'):
            self.assertTrue(clean_name(value).startswith('_'))
        self.assertEqual(clean_name('Font: A/B?'), 'Font- A-B-')
        with self.assertRaises(ValueError):
            clean_name('*?<>')

    def test_preview_does_not_modify_files(self):
        a = self.folder / 'a.ttf'
        make_font(a, '*Test')
        shutil.copyfile(a, self.folder / 'b.ttf')
        before = {str(p.relative_to(self.folder)): p.read_bytes() for p in self.folder.rglob('*') if p.is_file()}
        engine = self.run_renamer(apply=False)
        self.assertEqual(engine.duplicates, 1)
        self.assertEqual(before, {str(p.relative_to(self.folder)): p.read_bytes() for p in self.folder.rglob('*') if p.is_file()})

    def test_identical_files_leave_one(self):
        a = self.folder / 'a.ttf'
        make_font(a)
        before = a.read_bytes()
        shutil.copyfile(a, self.folder / 'b.ttf')
        engine = self.run_renamer()
        self.assertEqual(engine.duplicates, 1)
        remaining = list(self.folder.iterdir())
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0].read_bytes(), before)

    def test_different_contents_same_name_are_both_kept(self):
        make_font(self.folder / 'a.ttf', width=500)
        make_font(self.folder / 'b.ttf', width=600)
        before = {p.read_bytes() for p in self.folder.iterdir()}
        self.run_renamer()
        self.assertEqual({p.read_bytes() for p in self.folder.iterdir()}, before)
        names = {p.name for p in self.folder.iterdir()}
        self.assertIn('Test Regular.ttf', names)
        self.assertRegex(next(n for n in names if n != 'Test Regular.ttf'),
                         r'^Test Regular \[sha256 [0-9a-f]{12}\]\.ttf$')
        engine = self.run_renamer()
        self.assertEqual(engine.changed, 0)

    def set_metadata(self, path, values):
        with TTFont(path, recalcTimestamp=False) as font:
            for name_id, value in values.items():
                font['name'].removeNames(nameID=name_id)
                font['name'].setName(value, name_id, 3, 1, 0x0409)
            font.save(path)

    def test_collision_version_and_manufacturer(self):
        for name, version, maker in (('a', 'Version 1.00', 'Maker A'),
                                      ('b', 'Version 2.10', 'Maker A'),
                                      ('c', 'Version 2.10', 'Maker B')):
            path = self.folder / (name + '.ttf')
            make_font(path)
            self.set_metadata(path, {5: version, 8: maker})
        before = {p.read_bytes() for p in self.folder.glob('*.ttf')}
        self.run_renamer()
        self.assertEqual({p.name for p in self.folder.glob('*.ttf')},
                         {'Test Regular.ttf', 'Test Regular [v2.10].ttf',
                          'Test Regular [v2.10; Maker B].ttf'})
        self.assertEqual({p.read_bytes() for p in self.folder.glob('*.ttf')}, before)
        self.assertEqual(self.run_renamer().changed, 0)

    def test_collision_style_precedes_version(self):
        for name, style in (('a', 'Regular'), ('b', 'Condensed')):
            path = self.folder / (name + '.ttf')
            make_font(path)
            self.set_metadata(path, {17: style})
        self.run_renamer()
        self.assertTrue((self.folder / 'Test Regular [Condensed].ttf').exists())

    def test_metadata_only_added_for_collisions_and_preview_matches_apply(self):
        make_font(self.folder / 'a.ttf')
        make_font(self.folder / 'b.ttf', width=600)
        self.set_metadata(self.folder / 'b.ttf', {8: 'Vendor: / ?'})
        make_font(self.folder / 'c.ttf', 'Other')
        preview = self.run_renamer(apply=False)
        proposed = {ref.path.name for ref in preview.reserved.values()}
        self.run_renamer()
        self.assertEqual(proposed, {p.name for p in self.folder.glob('*.ttf')})
        self.assertIn('Other.ttf', proposed)

    def test_identical_copies_kept_with_hash_then_number(self):
        make_font(self.folder / 'a.ttf')
        shutil.copyfile(self.folder / 'a.ttf', self.folder / 'b.ttf')
        shutil.copyfile(self.folder / 'a.ttf', self.folder / 'c.ttf')
        self.run_renamer(keep_duplicates=True)
        self.assertEqual(len(list(self.folder.glob('*.ttf'))), 3)
        self.assertEqual(self.run_renamer(keep_duplicates=True).changed, 0)

    def test_existing_target_identical(self):
        make_font(self.folder / 'Test Regular.ttf')
        shutil.copyfile(self.folder / 'Test Regular.ttf', self.folder / 'a.ttf')
        self.run_renamer()
        self.assertEqual([p.name for p in self.folder.iterdir()], ['Test Regular.ttf'])

    def test_existing_target_different(self):
        make_font(self.folder / 'Test Regular.ttf', width=500)
        make_font(self.folder / 'a.ttf', width=600)
        self.run_renamer()
        self.assertEqual(len(list(self.folder.iterdir())), 2)

    def test_keep_duplicates_option(self):
        make_font(self.folder / 'a.ttf')
        shutil.copyfile(self.folder / 'a.ttf', self.folder / 'b.ttf')
        self.run_renamer(keep_duplicates=True)
        self.assertEqual(len(list(self.folder.iterdir())), 2)

    def test_deduplication_across_subdirectories(self):
        make_font(self.folder / 'a.ttf')
        sub = self.folder / 'sub'
        sub.mkdir()
        shutil.copyfile(self.folder / 'a.ttf', sub / 'b.ttf')
        self.run_renamer()
        self.assertEqual(len(list(self.folder.rglob('*.ttf'))), 1)

    def test_chinese_arabic_cyrillic_original_preserved(self):
        for name in ('黑体', 'العربية', 'Пример'):
            with self.subTest(name=name):
                stem = filename_stem(name)
                self.assertTrue(stem.endswith(f'[{name}]'))
                self.assertTrue(stem.split(' [')[0].isascii())
                self.assertEqual(filename_stem(name, False), name)

    def test_native_name_selected_even_with_english_name(self):
        path = self.folder / 'a.ttf'
        make_font(path)
        with TTFont(path) as font:
            font['name'].setName('العربية', 4, 3, 1, 0x0401)
            self.assertEqual(get_font_name(font), 'العربية')

    def test_malformed_unicode_ascii_not_treated_as_chinese(self):
        path = self.folder / 'a.ttf'
        make_font(path, 'A Charming Font Expanded')
        with TTFont(path) as font:
            font['name'].setName(b'A Charming Font Expanded', 4, 0, 0, 0)
            self.assertEqual(get_font_name(font), 'A Charming Font Expanded')

    def test_valid_korean_name_outranks_long_corrupt_encoding_guess(self):
        path=self.folder/'source.ttf'
        make_font(path)
        native='\uc591\uc7ac\ube14\ub7ed\uccb4'
        from fontTools.ttLib.tables._n_a_m_e import NameRecord
        raw=native.encode('euc_kr')
        with TTFont(path) as font:
            font['name'].names=[]
            for name_id in (1,4,6):
                for language,payload in [(0x0412,b''.join(bytes((0,b)) for b in raw)),(0x0409,raw)]:
                    record=NameRecord()
                    record.nameID=name_id; record.platformID=3; record.platEncID=5; record.langID=language; record.string=payload
                    font['name'].names.append(record)
            self.assertEqual(get_font_name(font),native)
            font.save(path)
        original=path.read_bytes()
        self.run_renamer(apply=False)
        self.assertEqual(path.read_bytes(),original)
        self.assertIn('YangJaeBeulLeogChe',self.log.getvalue())
        self.run_renamer()
        self.assertEqual((self.folder/(filename_stem(native)+'.ttf')).read_bytes(),original)

    def test_unicode_name_with_nulls_does_not_outrank_valid_record(self):
        path=self.folder/'source.ttf'
        make_font(path)
        with TTFont(path) as font:
            font['name'].setName('bad\x00long\x00name\x00',4,3,1,0x0412)
            self.assertEqual(get_font_name(font),'Test Regular')

    def test_transliterated_actual_font(self):
        path = self.folder / 'a.ttf'
        make_font(path, '黑体')
        data = path.read_bytes()
        self.run_renamer()
        target = self.folder / (filename_stem('黑体') + '.ttf')
        self.assertEqual(target.read_bytes(), data)

    def test_malformed_font_kept_and_continues(self):
        bad = self.folder / 'a.ttf'
        bad.write_bytes(b'not a font')
        make_font(self.folder / 'b.ttf')
        engine = Renamer(apply=True)
        engine.process(collect_files([self.folder]))
        self.assertEqual(engine.errors, 1)
        self.assertEqual(bad.read_bytes(), b'not a font')
        self.assertTrue((self.folder / 'Test Regular.ttf').exists())

    def test_non_font_files_and_repeated_roots(self):
        make_font(self.folder / 'a.ttf')
        (self.folder / 'readme.txt').write_text('keep me')
        self.assertEqual(len(collect_files([self.folder, self.folder])), 1)
        self.run_renamer()
        self.assertEqual((self.folder / 'readme.txt').read_text(), 'keep me')

    def test_duplicate_changed_after_comparison_is_kept(self):
        make_font(self.folder / 'a.ttf')
        b = self.folder / 'b.ttf'
        shutil.copyfile(self.folder / 'a.ttf', b)
        engine = Renamer(apply=True)
        engine.process([self.folder / 'a.ttf'])
        old_data = b.read_bytes()
        ref = engine.duplicate(old_data)
        b.write_bytes(old_data + b'changed')
        with self.assertRaises(RuntimeError):
            engine.remove_duplicate(b, old_data, ref)
        self.assertTrue(b.exists())

    def test_destination_appearing_during_rename_not_overwritten(self):
        source = self.folder / 'a.ttf'
        make_font(source)
        target = self.folder / 'Test Regular.ttf'
        engine = Renamer(apply=True)
        original = engine.destination
        def race(*args, **kwargs):
            result = original(*args, **kwargs)
            target.write_bytes(b'new occupant')
            return result
        with patch.object(engine, 'destination', side_effect=race):
            engine.process([source])
        self.assertEqual(engine.errors, 1)
        self.assertTrue(source.exists())
        self.assertEqual(target.read_bytes(), b'new occupant')

    def test_collection_preview_and_apply_preserve_original(self):
        make_font(self.folder / 'one.ttf', 'One')
        make_font(self.folder / 'two.ttf', 'Two')
        path = self.folder / 'collection.ttc'
        collection = TTCollection()
        collection.fonts = [TTFont(self.folder / 'one.ttf'), TTFont(self.folder / 'two.ttf')]
        collection.save(path)
        collection.close()
        (self.folder / 'one.ttf').unlink()
        (self.folder / 'two.ttf').unlink()
        original = path.read_bytes()
        engine = self.run_renamer(apply=False)
        self.assertEqual(engine.changed, 2)
        self.assertEqual(len(list(self.folder.iterdir())), 1)
        self.run_renamer()
        self.assertEqual(path.read_bytes(), original)
        self.assertTrue((self.folder / 'One.ttf').exists())
        self.assertTrue((self.folder / 'Two.ttf').exists())
        engine = self.run_renamer()
        self.assertEqual(engine.changed, 0)
        self.assertEqual(len(list(self.folder.iterdir())), 3)

    def test_filename_length_for_windows(self):
        stem = filename_stem('黑体' * 200)
        self.assertLessEqual(len(stem.encode('utf-16-le')) // 2, 180)
        self.assertTrue(stem.endswith(']'))

    def test_otf_extension_is_preserved(self):
        path = self.folder / 'a.otf'
        fb = FontBuilder(1000, isTTF=False)
        fb.setupGlyphOrder(['.notdef'])
        fb.setupCharacterMap({})
        fb.setupHorizontalMetrics({'.notdef': (500, 0)})
        fb.setupHorizontalHeader(ascent=800, descent=-200)
        fb.setupNameTable({'familyName': 'OpenType Test', 'styleName': 'Regular',
                          'fullName': 'OpenType Test', 'psName': 'OpenType-Test'})
        fb.setupOS2(sTypoAscender=800, sTypoDescender=-200,
                   usWinAscent=800, usWinDescent=200)
        from fontTools.pens.t2CharStringPen import T2CharStringPen
        pen = T2CharStringPen(500, None)
        fb.setupCFF('OpenType-Test', {}, {'.notdef': pen.getCharString()}, {})
        fb.setupPost()
        fb.save(path)
        data = path.read_bytes()
        self.run_renamer()
        self.assertEqual((self.folder / 'OpenType Test.otf').read_bytes(), data)

    def test_cli_defaults_to_preview(self):
        make_font(self.folder / 'a.ttf')
        self.assertEqual(main([str(self.folder)]), 0)
        self.assertTrue((self.folder / 'a.ttf').exists())

    def test_identical_collections_leave_one_original(self):
        font_path = self.folder / 'font.ttf'
        make_font(font_path)
        collection = TTCollection()
        collection.fonts = [TTFont(font_path)]
        collection.save(self.folder / 'a.ttc')
        collection.close()
        font_path.unlink()
        shutil.copyfile(self.folder / 'a.ttc', self.folder / 'b.ttc')
        original = (self.folder / 'a.ttc').read_bytes()
        engine = self.run_renamer()
        self.assertEqual(engine.duplicates, 1)
        remaining = list(self.folder.glob('*.ttc'))
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0].read_bytes(), original)

    def test_normalized_hash_collision_is_stable_on_second_run(self):
        make_font(self.folder / 'a.ttf', ' *Test ', width=500)
        make_font(self.folder / 'b.ttf', ' *Test ', width=600)
        engine = self.run_renamer()
        normalize_retained_names(engine)
        names = {p.name for p in self.folder.glob('*.ttf')}
        repeated = self.run_renamer()
        normalize_retained_names(repeated)
        self.assertEqual(repeated.changed, 0)
        self.assertEqual(names, {p.name for p in self.folder.glob('*.ttf')})

    def test_normalized_collection_is_not_extracted_again(self):
        source = self.folder / 'source.ttf'
        make_font(source, ' Test ')
        collection = TTCollection()
        collection.fonts = [TTFont(source)]
        collection.save(self.folder / 'collection.ttc')
        collection.close()
        source.unlink()
        engine = self.run_renamer()
        normalize_retained_names(engine)
        before = {str(p.relative_to(self.folder)): p.read_bytes() for p in self.folder.rglob('*') if p.is_file()}
        repeated = self.run_renamer()
        normalize_retained_names(repeated)
        self.assertEqual(repeated.changed, 0)
        self.assertEqual(before, {str(p.relative_to(self.folder)): p.read_bytes() for p in self.folder.rglob('*') if p.is_file()})

    def test_collection_bad_member_does_not_block_good_member(self):
        bad = self.folder / 'bad.ttf'
        good = self.folder / 'good.ttf'
        make_font(bad, '*?')
        with TTFont(bad, recalcTimestamp=False) as font:
            for record in font['name'].names:
                if record.nameID == 6:
                    record.string = '*?'.encode(record.getEncoding())
            font.save(bad)
        make_font(good, 'Good')
        source = self.folder / 'collection.ttc'
        collection = TTCollection()
        collection.fonts = [TTFont(bad), TTFont(good)]
        collection.save(source)
        collection.close()
        bad.unlink()
        good.unlink()
        original = source.read_bytes()
        engine = Renamer(apply=True)
        engine.process([source])
        self.assertEqual(engine.errors, 1)
        self.assertTrue((self.folder / 'Good.ttf').exists())
        self.assertEqual(source.read_bytes(), original)

    def test_long_bilingual_collision_preserves_brackets(self):
        name = '黑体' * 100
        make_font(self.folder / 'a.ttf', name, width=500)
        make_font(self.folder / 'b.ttf', name, width=600)
        self.run_renamer()
        for path in self.folder.glob('*.ttf'):
            self.assertEqual(path.stem.count('['), path.stem.count(']'))
            self.assertLessEqual(len(path.stem.encode('utf-16-le')) // 2, 180)
            self.assertLessEqual(len((path.name + '.original.bak').encode('utf-8')), 255)

    def test_long_native_manufacturer_collision_preserves_brackets(self):
        for filename, maker in (('a.ttf', '黑体' * 100), ('b.ttf', 'العربية' * 100)):
            path = self.folder / filename
            make_font(path, 'Test')
            self.set_metadata(path, {8: maker})
        self.run_renamer()
        for path in self.folder.glob('*.ttf'):
            self.assertEqual(path.stem.count('['), path.stem.count(']'))
            self.assertLessEqual(len(path.stem.encode('utf-16-le')) // 2, 180)
            self.assertLessEqual(len((path.name + '.original.bak').encode('utf-8')), 255)

    def test_false_backup_does_not_authorize_duplicate_removal(self):
        make_font(self.folder / 'a.ttf', 'Test', width=500)
        make_font(self.folder / 'b.ttf', 'Test', width=600)
        fake = self.folder / 'b.ttf.original.bak'
        shutil.copyfile(self.folder / 'a.ttf', fake)
        before = {p.read_bytes() for p in self.folder.glob('*.ttf')}
        engine = self.run_renamer()
        self.assertEqual(engine.duplicates, 0)
        self.assertEqual(before, {p.read_bytes() for p in self.folder.glob('*.ttf')})

    def test_existing_backup_blocks_replacement_without_overwrite(self):
        source = self.folder / 'Test.ttf'
        make_font(source, ' Test ')
        original = source.read_bytes()
        backup = source.with_name(source.name + '.original.bak')
        backup.write_bytes(b'previous backup')
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 0)
        self.assertEqual(engine.errors, 1)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(backup.read_bytes(), b'previous backup')

    def test_variable_fonts_with_same_name_remain_distinct(self):
        from fontTools.ttLib import newTable
        from fontTools.ttLib.tables._f_v_a_r import Axis
        for filename, weight in (('a.ttf', 400), ('b.ttf', 500)):
            path = self.folder / filename
            make_font(path, 'Variable Test')
            with TTFont(path, recalcTimestamp=False) as font:
                font['fvar'] = newTable('fvar')
                axis = Axis()
                axis.axisTag = 'wght'
                axis.minValue, axis.defaultValue, axis.maxValue = 100, weight, 900
                axis.flags, axis.axisNameID = 0, 256
                font['fvar'].axes, font['fvar'].instances = [axis], []
                font['name'].setName('Weight', 256, 3, 1, 0x0409)
                font.save(path)
        before = {p.read_bytes() for p in self.folder.glob('*.ttf')}
        self.run_renamer()
        self.assertEqual(before, {p.read_bytes() for p in self.folder.glob('*.ttf')})
        self.assertEqual(self.run_renamer().changed, 0)

    def test_zero_mac_names_recovered_with_backup_and_idempotence(self):
        source = self.folder / 'original.ttf'
        make_font(source, '1')
        with TTFont(source, recalcTimestamp=False) as font:
            for name_id in (1, 2, 4, 6):
                font['name'].setName(b'\x00' * 6, name_id, 1, 0, 0)
            font.save(source)
        original = source.read_bytes()
        preview = self.run_renamer(apply=False)
        self.assertEqual(normalize_retained_names(preview), 1)
        self.assertEqual(source.read_bytes(), original)
        engine = self.run_renamer()
        self.assertEqual(normalize_retained_names(engine), 1)
        target = self.folder / '1.ttf'
        with TTFont(target) as font:
            for name_id in (1, 2, 4, 6):
                self.assertEqual(font['name'].getName(name_id, 1, 0, 0).toUnicode(),
                                 font['name'].getName(name_id, 3, 1, 0x0409).toUnicode())
            self.assertEqual(normalize_internal_names(font), [])
        self.assertEqual((self.folder / 'BAK' / '1.ttf.original.bak').read_bytes(), original)

    def test_zero_mac_recovery_rejects_conflicts_and_wrong_language(self):
        source = self.folder / 'original.ttf'
        make_font(source)
        with TTFont(source) as font:
            font['name'].setName(b'\x00' * 6, 1, 1, 0, 0)
            font['name'].setName('Different', 1, 3, 0, 0x0409)
            font['name'].setName(b'\x00' * 6, 4, 1, 0, 6)
            before = [r.toBytes() for r in font['name'].names]
            with self.assertLogs('fontTools', level='WARNING'):
                self.assertEqual(normalize_internal_names(font), [])
            self.assertEqual(before, [r.toBytes() for r in font['name'].names])

    def test_zero_mac_recovery_preserves_unencodable_native_name(self):
        source = self.folder / 'original.ttf'
        make_font(source)
        with TTFont(source) as font:
            font['name'].setName(b'\x00' * 6, 1, 1, 0, 0)
            font['name'].setName('字体', 1, 3, 1, 0x0409)
            before = [r.toBytes() for r in font['name'].names]
            with self.assertLogs('fontTools', level='WARNING'):
                self.assertEqual(normalize_internal_names(font), [])
            self.assertEqual(before, [r.toBytes() for r in font['name'].names])

    def test_null_corruption_preserved_instead_of_cleaned(self):
        path=self.folder/'source.ttf'
        make_font(path)
        with TTFont(path) as font:
            font['name'].setName('\x00\u3000\x00\u3100\x00\u4e00\x00',1,0,0,0)
            font['name'].setName('\x00\x00@\x00\x00\x00a\x00\x00\x00o\x00\x00\x00l\x00\x00\x00.',4,1,0,0)
            font['name'].setName('Test Regular',4,3,1,0x409)
            damaged={ (r.nameID,r.platformID,r.platEncID,r.langID):r.toBytes() for r in font['name'].names if '\x00' in r.toUnicode() }
            with self.assertLogs('fontTools',level='WARNING') as warnings:
                normalize_internal_names(font)
            self.assertTrue(any('null characters preserved' in m for m in warnings.output))
            for r in font['name'].names:
                key=(r.nameID,r.platformID,r.platEncID,r.langID)
                if key in damaged: self.assertEqual(r.toBytes(),damaged[key])

    def test_transliteration_empty_anyascii_falls_back_to_original(self):
        for replacement in ('', '???'):
            with patch('aoni_font_renamer.names.anyascii', return_value=replacement):
                self.assertEqual(filename_stem('黑体', transliterate=True), '黑体')

    def test_discard_nonfont_reads_header_only_for_valid_font(self):
        source = self.folder / 'valid.ttf'
        make_font(source)
        engine = Renamer(apply=False, quarantine_invalid=True)
        with patch.object(Path, 'read_bytes', side_effect=AssertionError('should not read full valid font')):
            self.assertFalse(engine.discard_nonfont(source))

    def test_no_recursive_skips_subfolders(self):
        root_font = self.folder / 'root.ttf'
        child = self.folder / 'sub'
        child.mkdir()
        child_font = child / 'nested.ttf'
        make_font(root_font, 'Root Font')
        make_font(child_font, 'Nested Font')
        self.assertEqual(collect_files([self.folder], recursive=False), [root_font.resolve()])
        self.assertEqual(len(collect_files([self.folder], recursive=True)), 2)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main([str(self.folder), '--no-recursive']), 0)
        self.assertIn('root.ttf', output.getvalue())
        self.assertNotIn('nested.ttf', output.getvalue())

    def test_gui_events_emit_structured_json_and_stay_out_of_log(self):
        import json
        source = self.folder / 'source.ttf'
        make_font(source, ' Test ')
        logfile = self.folder / 'events.log'
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(main([str(source), '--normalize-internal', '--gui-events', '--log', str(logfile)]), 0)
        events = [json.loads(line[11:]) for line in stdout.getvalue().splitlines() if line.startswith('GUI_EVENT: ')]
        types = {event.get('type') for event in events}
        self.assertTrue({'progress', 'op', 'summary'}.issubset(types), types)
        self.assertTrue(any(e.get('type') == 'op' and e.get('action') == 'rename' for e in events), events)
        self.assertTrue(any(e.get('type') == 'op' and e.get('action') == 'internal' for e in events), events)
        self.assertNotIn('GUI_EVENT:', logfile.read_text(encoding='utf-8'))

    def test_mac_directory_allows_multiline_copyright(self):
        source = self.folder / 'copyright.ttf'
        make_font(source, 'Test')
        values = ['Copyright Line 1\r\nLine 2', 'Test', 'Regular', 'Unique Test',
                  'Test', 'Version 1.0', 'Test-Regular']
        with TTFont(source, recalcTimestamp=False) as font:
            font['name'].names = []
            for name_id, value in enumerate(values):
                font['name'].setName(value, name_id, 1, 0, 0)
                font['name'].setName(value, name_id, 3, 1, 0x0409)
            font.save(source)
        data = bytearray(source.read_bytes())
        with TTFont(source, lazy=True) as font:
            offset = font.reader.tables['name'].offset
        payload = b' trademark of H. Berthold AG. '
        data[offset + 6:offset + 6 + len(payload)] = payload
        source.write_bytes(data)
        engine = self.run_renamer(apply=False)
        self.assertEqual(normalize_retained_names(engine), 1)

    def test_discard_nonfont_bounds_long_collision_filename(self):
        long_stem = 'a' * 210
        discarded = self.folder / 'DESCARTADOS'
        discarded.mkdir()
        existing_name = f"{'a' * 180}.woff"
        (discarded / existing_name).write_bytes(b'old')
        source = self.folder / f'{long_stem}.woff'
        source.write_bytes(b'not a font')
        engine = Renamer(apply=True, quarantine_invalid=True)
        engine.process([source])
        self.assertEqual(engine.errors, 0)
        self.assertEqual(engine.quarantined, 1)
        moved = [p for p in discarded.iterdir() if p.name != existing_name]
        self.assertEqual(len(moved), 1)
        self.assertLessEqual(len(moved[0].stem.encode('utf-16-le')) // 2, 180)
        self.assertIn('(2)', moved[0].stem)
        self.assertEqual(moved[0].read_bytes(), b'not a font')

    def test_manifest_and_undo_reverses_operations_and_protects_modified_files(self):
        from aoni_font_renamer.manifest import undo_manifest
        # Prepare rename + internal edit, exact duplicate, discarded file, and TTC extraction.
        original_font = self.folder / 'messy.ttf'
        make_font(original_font, ' Clean Me ')
        original_bytes = original_font.read_bytes()
        original_dates = self.historic_dates(original_font)
        dup_font = self.folder / 'dup_copy.ttf'
        shutil.copy2(original_font, dup_font)
        original_dates.restore(dup_font)
        empty = self.folder / 'empty.woff'
        empty.touch()
        ttc = self.folder / 'pack.ttc'
        m1 = self.folder / 'm1.ttf'
        make_font(m1, 'Member One')
        with TTFont(m1) as f1:
            collection = TTCollection()
            collection.fonts = [f1]
            collection.save(ttc)
        m1.unlink()
        manifest = self.folder / 'run.json'
        self.assertEqual(main([str(self.folder), '--apply', '--normalize-internal',
                               '--quarantine-invalid', '--manifest', str(manifest)]), 0)
        self.assertTrue(manifest.is_file())
        self.assertFalse(original_font.exists())
        self.assertFalse(dup_font.exists())
        self.assertFalse(empty.exists())
        self.assertTrue((self.folder / 'Clean Me.ttf').is_file())
        self.assertTrue((self.folder / 'BAK' / 'Clean Me.ttf.original.bak').is_file())
        self.assertTrue((self.folder / 'DESCARTADOS' / 'empty.woff').is_file())
        self.assertTrue((self.folder / 'Member One.ttf').is_file())
        # Preview undo leaves disk unchanged.
        restored, errors = undo_manifest(manifest, apply=False)
        self.assertEqual(errors, 0)
        self.assertGreaterEqual(restored, 5)
        self.assertFalse(original_font.exists())
        # Apply undo restores everything and removes empty BAK / DESCARTADOS.
        restored, errors = undo_manifest(manifest, apply=True)
        self.assertEqual(errors, 0)
        self.assertEqual(original_font.read_bytes(), original_bytes)
        self.assertEqual(dup_font.read_bytes(), original_bytes)
        self.assert_original_dates(original_font, original_dates)
        self.assert_original_dates(dup_font, original_dates)
        self.assertTrue(empty.is_file())
        self.assertFalse((self.folder / 'Member One.ttf').exists())
        self.assertFalse((self.folder / 'BAK').exists())
        self.assertFalse((self.folder / 'DESCARTADOS').exists())
        # Modifying a renamed file after apply causes undo to skip it safely.
        solo = self.folder / 'solo.ttf'
        make_font(solo, 'Solo Font')
        manifest2 = self.folder / 'run2.json'
        self.assertEqual(main([str(solo), '--apply', '--manifest', str(manifest2)]), 0)
        renamed = self.folder / 'Solo Font.ttf'
        renamed.write_bytes(renamed.read_bytes() + b'tampered')
        self.assertEqual(main(['--undo', str(manifest2), '--apply']), 1)
        self.assertFalse(solo.exists())
        self.assertTrue(renamed.is_file())


if __name__ == '__main__':
    unittest.main()
