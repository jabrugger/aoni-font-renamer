#!/usr/bin/env python3
"""Rename font files safely, preserving distinct contents and Unicode names."""
import argparse
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile

from fontTools.ttLib import TTCollection, TTFont

try:
    from . import __version__ as PACKAGE_VERSION
except ImportError:
    PACKAGE_VERSION = '0.5.0.dev0'

from .logging_utils import (FontDiagnosticHandler, TeeOutput, TimestampedLog,
                            font_diagnostics, local_timestamp, text_log)
from .manifest import RunManifest, undo_manifest
from .names import (DISPLAY_NAME_IDS, FONT_SUFFIXES, PREFERRED_IDS,
                    PREFERRED_NAME_IDS, SINGLE_FONT_SUFFIXES,
                    ambiguous_legacy_name, clean_display_name, clean_name,
                    decode_name, decoded_name_with_quality, filename_stem,
                    fit_stem, get_current_family_name, get_font_name,
                    has_non_latin_letters, identification_metadata,
                    portable_stem, strip_leading_manicule, truncate_name,
                    usable_style)
from .normalize import (backup_path, empty_name_padding, normalize_internal_names,
                        normalized_bytes, recover_mac_directory, recover_style,
                        recover_zero_mac_name)
from .timestamps import FileDates


def same_path(left, right):
    return os.path.normcase(str(left)) == os.path.normcase(str(right))


def normalize_retained_names(renamer):
    """Run after deduplication so only original byte identity removes files."""
    items = [ref for ref in renamer.reserved.values()
             if ref.path.parent.name.casefold() != 'descartados'
             and ref.path.suffix.lower() in SINGLE_FONT_SUFFIXES]
    total = len(items)
    count = 0
    renamer.emit({'type': 'progress', 'phase': 'internal', 'current': 0, 'total': total, 'name': ''})
    for index, ref in enumerate(items, 1):
        if renamer.should_cancel():
            break
        renamer.emit({'type': 'progress', 'phase': 'internal', 'current': index - 1, 'total': total, 'name': ref.path.name})
        if renamer.apply:
            renamer.emit({'type': 'status', 'path': str(ref.path), 'phase': 'internal', 'status': 'processing'})
        errors = renamer.errors
        did_change = False
        try:
            original_dates = FileDates.capture(ref.path) if renamer.apply else None
            original = ref.read()
            with font_diagnostics(ref.path, renamer.on_event), TTFont(io.BytesIO(original), recalcTimestamp=False) as font:
                changes = normalize_internal_names(font)
                if changes:
                    lines = [f'INTERNAL:\n  FILE: {ref.path.name}\n  FOLDER: {ref.path.parent}']
                    for name_id, old, new in changes:
                        label = f'NAME ID {name_id}' if isinstance(name_id, int) else f'TABLE {name_id}'
                        lines.append(f'  {label}:\n    CURRENT: {old!r}\n    NEW: {new!r}')
                    detail = '\n'.join(lines)
                    print(detail)
                    renamer.emit({'type': 'op', 'action': 'internal', 'folder': str(ref.path.parent),
                                  'current': ref.path.name, 'new': ref.path.name, 'detail': detail})
                    if renamer.apply:
                        # Editing metadata invalidates an existing digital signature.
                        if 'DSIG' in font:
                            del font['DSIG']
                        buffer = io.BytesIO()
                        font.save(buffer)
                        updated = buffer.getvalue()
                        # Ensure the saved result can be read before replacing a file.
                        with TTFont(io.BytesIO(updated)) as check:
                            if check.flavor != font.flavor or check.sfntVersion != font.sfntVersion:
                                raise RuntimeError('Font format changed during normalization')
                            if normalize_internal_names(check):
                                raise RuntimeError('Internal normalization did not round-trip')
                        backup = backup_path(ref.path)
                        legacy_backup = ref.path.with_name(ref.path.name + '.original.bak')
                        if backup.parent.is_symlink():
                            raise ValueError(f'Backup folder is a symlink: {backup.parent}')
                        if backup.exists() or backup.is_symlink() or legacy_backup.exists() or legacy_backup.is_symlink():
                            raise FileExistsError(f'Backup already exists; source kept: {backup}')
                        if ref.path.read_bytes() != original:
                            raise RuntimeError('Source changed; normalization skipped')
                        backup.parent.mkdir(exist_ok=True)
                        with backup.open('xb') as output:
                            output.write(original)
                        original_dates.restore(backup)
                        temp_path = None
                        try:
                            with tempfile.NamedTemporaryFile(dir=ref.path.parent, delete=False) as output:
                                temp_path = Path(output.name)
                                output.write(updated)
                            original_dates.restore(temp_path)
                            if ref.path.read_bytes() != original:
                                raise RuntimeError('Source changed; normalization skipped')
                            os.replace(temp_path, ref.path)
                        finally:
                            if temp_path is not None:
                                temp_path.unlink(missing_ok=True)
                        if renamer.manifest is not None:
                            renamer.manifest.record(
                                'normalize',
                                path=str(ref.path),
                                backup=str(backup),
                                original_sha256=hashlib.sha256(original).hexdigest(),
                                normalized_sha256=hashlib.sha256(updated).hexdigest(),
                                original_dates=original_dates.to_dict(),
                            )
                    count += 1
                    did_change = True
        except Exception as exc:
            renamer.errors += 1
            detail = f'ERROR (internal names kept): {ref.path}: {exc}'
            print(detail)
            renamer.emit({'type': 'op', 'action': 'error', 'folder': str(ref.path.parent),
                          'current': ref.path.name, 'new': ref.path.name, 'detail': detail})
        if renamer.apply:
            renamer.emit({'type': 'status', 'path': str(ref.path), 'phase': 'internal',
                          'status': 'error' if renamer.errors > errors else ('done' if did_change else 'unchanged')})
        renamer.emit({'type': 'progress', 'phase': 'internal', 'current': index, 'total': total, 'name': ref.path.name})
    return count


@dataclass
class Retained:
    path: Path
    original_path: Path
    data: bytes | None = None

    def read(self):
        return self.data if self.data is not None else self.original_path.read_bytes()


class Renamer:
    def __init__(self, apply=False, keep_duplicates=False, transliterate=True,
                 cancel_requested=None, quarantine_invalid=False, on_event=None,
                 manifest=None):
        self.quarantine_invalid = quarantine_invalid
        self.quarantined = 0
        self.cancel_requested = cancel_requested
        self.cancelled = False
        self.apply = apply
        self.keep_duplicates = keep_duplicates
        self.transliterate = transliterate
        self.on_event = on_event
        self.manifest = manifest
        self.seen = {}
        self.reserved = {}
        self.metadata = {}
        self.normalized_origins = OrderedDict()
        self.normalized_origin_bytes = 0
        self.changed = self.duplicates = self.errors = 0

    def emit(self, payload):
        if self.on_event is not None:
            self.on_event(payload)

    def should_cancel(self):
        if self.cancelled or (self.cancel_requested is not None and self.cancel_requested()):
            self.cancelled = True
            return True
        return False

    def key(self, path):
        return os.path.normcase(str(path))

    def remember(self, data, reference, digest=None):
        if digest is None:
            digest = hashlib.sha256(data).digest()
        self.seen.setdefault(digest, []).append(reference)
        self.reserved[self.key(reference.path)] = reference

    def duplicate(self, data, digest=None):
        if not self.keep_duplicates:
            if digest is None:
                digest = hashlib.sha256(data).digest()
            for ref in self.seen.get(digest, []):
                # Hash narrows candidates; byte-for-byte comparison decides.
                if ref.read() == data:
                    return ref
        return None

    def original_before_normalization(self, path, data, digest=None):
        """Trust validated backups; bound caching instead of retaining the collection."""
        if digest is None:
            digest = hashlib.sha256(data).digest()
        key = (self.key(path), digest)
        if key in self.normalized_origins:
            original = self.normalized_origins[key]
            self.normalized_origins.move_to_end(key)
            return data if original is None else original
        original = None
        for backup in (backup_path(path), path.with_name(path.name + '.original.bak')):
            if backup.is_file() and not backup.is_symlink() and not backup.parent.is_symlink():
                try:
                    candidate = backup.read_bytes()
                    if normalized_bytes(candidate) == data:
                        original = candidate
                        break
                except Exception:
                    pass
        # No backup: retain only a sentinel, never the input font's bytes.
        size = len(original) if original is not None else 0
        limit = 16 * 1024 * 1024
        if size <= limit:
            while self.normalized_origins and (len(self.normalized_origins) >= 64
                                               or self.normalized_origin_bytes + size > limit):
                _, evicted = self.normalized_origins.popitem(last=False)
                self.normalized_origin_bytes -= len(evicted) if evicted is not None else 0
            self.normalized_origins[key] = original
            self.normalized_origin_bytes += size
        return data if original is None else original

    def destination(self, source, stem, extension, data, identity_data=None, extraction=False, digest=None):
        number = 1
        labels = []
        if digest is None:
            digest = hashlib.sha256(data).digest()
        identity_hex = digest.hex() if identity_data is None or identity_data is data else hashlib.sha256(identity_data).hexdigest()

        def metadata(blob, blob_digest=None):
            key = hashlib.sha256(blob).digest() if blob_digest is None else blob_digest
            if key not in self.metadata:
                self.metadata[key] = identification_metadata(blob, self.transliterate)
            return self.metadata[key]

        while True:
            suffix = (' [' + '; '.join(labels) + ']') if labels else ''
            if number > 1:
                suffix += f' ({number})'
            base = portable_stem(stem, 180 - len(suffix.encode('utf-16-le')) // 2,
                                 235 - len(suffix.encode('utf-8')))
            target = source.parent / f'{base}{suffix}{extension}'
            ref = self.reserved.get(self.key(target))
            hash_labeled = any(label.startswith('sha256 ') for label in labels)
            if hash_labeled and self.keep_duplicates and not extraction:
                if ref is None and (same_path(target, source) or not target.exists()):
                    return target, None
                number += 1
                continue
            occupant = None
            if ref is not None:
                occupant = ref.read()
                if not self.keep_duplicates and occupant == data:
                    return target, ref
                if extraction and self.original_before_normalization(ref.original_path, occupant) == data:
                    return target, ref
            elif same_path(target, source):
                return target, None
            elif not target.exists():
                return target, None
            elif not target.is_symlink() and target.is_file():
                occupant = target.read_bytes()
                if not self.keep_duplicates and occupant == data:
                    return target, Retained(target, target)
                if extraction and self.original_before_normalization(target, occupant) == data:
                    return target, Retained(target, target)
            extra = None
            if occupant is not None and occupant != data and not hash_labeled:
                own = metadata(data, digest)
                other = metadata(occupant)
                for key in ('style', 'version', 'maker', 'weight', 'width', 'postscript', 'id'):
                    value = own.get(key)
                    if (value and other.get(key) and value.casefold() != other[key].casefold()
                            and value not in labels):
                        extra = value
                        break
            if extra and len(labels) < 2:
                labels.append(extra)
            elif not hash_labeled:
                labels.append('sha256 ' + identity_hex[:12])
            else:
                # Exact copies deliberately retained, or a hash/name collision.
                number += 1

    def remove_duplicate(self, source, data, ref, digest=None):
        if same_path(source, ref.path):
            return
        detail = f'DUPLICATE:\n  CURRENT: {source.name}\n  FOLDER: {source.parent}\n  KEEP: {ref.path}'
        print(detail)
        self.emit({'type': 'op', 'action': 'duplicate', 'folder': str(source.parent),
                   'current': source.name, 'new': '', 'detail': detail})
        if self.apply:
            if source.read_bytes() != data or ref.read() != data:
                raise RuntimeError('File changed since comparison; duplicate kept')
            original_dates = FileDates.capture(source)
            source.unlink()
            if self.manifest is not None:
                if digest is None:
                    digest = hashlib.sha256(data).digest()
                self.manifest.record(
                    'duplicate',
                    source=str(source),
                    keep=str(ref.original_path),
                    keep_target=str(ref.path),
                    sha256=digest.hex(),
                    original_dates=original_dates.to_dict(),
                )
        self.duplicates += 1

    def rename_font(self, source):
        data = source.read_bytes()
        digest = hashlib.sha256(data).digest()
        with TTFont(io.BytesIO(data), lazy=True) as font:
            stem = filename_stem(get_font_name(font), self.transliterate)
        ref = self.duplicate(data, digest)
        if ref is not None:
            self.remove_duplicate(source, data, ref, digest)
            return
        identity = self.original_before_normalization(source, data, digest)
        target, ref = self.destination(source, stem, source.suffix.lower(), data, identity, digest=digest)
        if ref is not None:
            self.remember(data, ref, digest)
            self.remove_duplicate(source, data, ref, digest)
            return
        if not same_path(source, target):
            detail = f'RENAME:\n  CURRENT: {source.name!r}\n  NEW: {target.name!r}\n  FOLDER: {source.parent}'
            print(detail)
            self.emit({'type': 'op', 'action': 'rename', 'folder': str(source.parent),
                       'current': source.name, 'new': target.name, 'detail': detail})
            if self.apply:
                if source.read_bytes() != data:
                    raise RuntimeError('Source changed since inspection; rename skipped')
                if os.name == 'nt':
                    # Windows rename refuses to overwrite an existing target.
                    source.rename(target)
                else:
                    # POSIX rename can overwrite: create the destination exclusively.
                    os.link(source, target)
                    source.unlink()
                if self.manifest is not None:
                    self.manifest.record(
                        'rename',
                        source=str(source),
                        target=str(target),
                        sha256=digest.hex(),
                    )
            self.changed += 1
        self.remember(data, Retained(target, target if self.apply else source), digest)

    def unpack_collection(self, source):
        source_dates = FileDates.capture(source) if self.apply else None
        collection_data = source.read_bytes()
        digest = hashlib.sha256(collection_data).digest()
        ref = self.duplicate(collection_data, digest)
        if ref is not None:
            self.remove_duplicate(source, collection_data, ref, digest)
            return
        with TTCollection(io.BytesIO(collection_data), recalcTimestamp=False) as collection:
            for index, font in enumerate(collection.fonts):
                if self.should_cancel():
                    break
                try:
                    self.extract_member(source, font, source_dates)
                except Exception as exc:
                    self.errors += 1
                    detail = f'ERROR (collection member {index} kept in original): {source}: {exc}'
                    print(detail)
                    self.emit({'type': 'op', 'action': 'error', 'folder': str(source.parent),
                               'current': source.name, 'new': source.name, 'detail': detail})
        self.remember(collection_data, Retained(source, source), digest)

    def extract_member(self, source, font, source_dates=None):
        stem = filename_stem(get_font_name(font), self.transliterate)
        extension = '.otf' if 'CFF ' in font or 'CFF2' in font else '.ttf'
        buffer = io.BytesIO()
        font.save(buffer)
        data = buffer.getvalue()
        digest = hashlib.sha256(data).digest()
        ref = self.duplicate(data, digest)
        if ref is not None:
            print(f'EXTRACT SKIPPED (identical): {source} -> {ref.path}')
            return
        target, ref = self.destination(source, stem, extension, data, extraction=True, digest=digest)
        if ref is not None:
            self.remember(data, ref, digest)
            print(f'EXTRACT SKIPPED (already present): {source} -> {target}')
            return
        detail = f'EXTRACT:\n  COLLECTION: {source.name}\n  NEW: {target.name}\n  FOLDER: {source.parent}\n  Collection retained.'
        print(detail)
        self.emit({'type': 'op', 'action': 'extract', 'folder': str(source.parent),
                   'current': source.name, 'new': target.name, 'detail': detail})
        if self.apply:
            with target.open('xb') as output:
                output.write(data)
            try:
                (source_dates or FileDates.capture(source)).restore(target)
            except Exception:
                target.unlink()
                raise
            if self.manifest is not None:
                self.manifest.record(
                    'extract',
                    collection=str(source),
                    target=str(target),
                    sha256=digest.hex(),
                )
        self.remember(data, Retained(target, target, None if self.apply else data), digest)
        self.changed += 1

    def discard_nonfont(self, source):
        with source.open('rb') as stream:
            header = stream.read(4)
        known = {b'\x00\x01\x00\x00', b'OTTO', b'true', b'typ1', b'ttcf', b'wOFF', b'wOF2'}
        if header and header in known:
            return False  # Parsing/metadata errors do not prove this is not a font.
        data = b'' if not header else source.read_bytes()
        reason = 'Empty file (0 bytes)' if not data else 'Unrecognized font format signature'
        folder = source.parent / 'DESCARTADOS'
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError(f'Unsafe discarded-files folder: {folder}')
        fits_unmodified = (len(source.stem.encode('utf-16-le')) // 2 <= 180
                           and len(source.stem.encode('utf-8')) <= 235)
        base_stem = source.stem if fits_unmodified else portable_stem(source.stem, 180, 235)
        target = folder / f'{base_stem}{source.suffix}'
        number = 2
        while target.exists() or target.is_symlink() or self.key(target) in self.reserved:
            suffix_tag = f' ({number})'
            short = portable_stem(source.stem,
                                  180 - len(suffix_tag.encode('utf-16-le')) // 2,
                                  235 - len(suffix_tag.encode('utf-8')))
            target = folder / f'{short}{suffix_tag}{source.suffix}'
            number += 1
        rel = str(Path('DESCARTADOS') / target.name)
        detail = f'DISCARD:\n  CURRENT: {source.name!r}\n  NEW: {rel!r}\n  FOLDER: {source.parent}\n  REASON: {reason}'
        print(detail)
        self.emit({'type': 'op', 'action': 'discard', 'folder': str(source.parent),
                   'current': source.name, 'new': rel, 'detail': detail})
        if self.apply:
            folder.mkdir(exist_ok=True)
            if source.read_bytes() != data:
                raise RuntimeError('Source changed; move to discarded files skipped')
            if os.name == 'nt':
                # Windows rename refuses to overwrite an existing target, preserves dates,
                # and works on FAT32/exFAT/network shares as well as NTFS.
                source.rename(target)
            else:
                # POSIX rename can overwrite: create the destination exclusively.
                os.link(source, target)
                try:
                    source.unlink()
                except Exception:
                    target.unlink()
                    raise
            if self.manifest is not None:
                self.manifest.record(
                    'discard',
                    source=str(source),
                    target=str(target),
                    sha256=hashlib.sha256(data).hexdigest(),
                )
        self.reserved[self.key(target)] = Retained(target, target if self.apply else source)
        self.changed += 1
        self.quarantined += 1
        return True

    def process(self, paths):
        total = len(paths)
        self.emit({'type': 'progress', 'phase': 'file', 'current': 0, 'total': total, 'name': ''})
        for index, source in enumerate(paths, 1):
            if self.should_cancel():
                break
            self.emit({'type': 'progress', 'phase': 'file', 'current': index - 1, 'total': total, 'name': source.name})
            if self.apply:
                self.emit({'type': 'status', 'path': str(source), 'phase': 'file', 'status': 'processing'})
            errors, changed, duplicates = self.errors, self.changed, self.duplicates
            try:
                with font_diagnostics(source, self.on_event):
                    if self.quarantine_invalid and self.discard_nonfont(source):
                        pass
                    elif source.suffix.lower() in {'.ttc', '.otc'}:
                        self.unpack_collection(source)
                    else:
                        self.rename_font(source)
            except Exception as exc:
                self.errors += 1
                detail = f'ERROR (kept): {source}: {exc}'
                print(detail)
                self.emit({'type': 'op', 'action': 'error', 'folder': str(source.parent),
                           'current': source.name, 'new': source.name, 'detail': detail})
            if self.apply:
                status = ('error' if self.errors > errors
                          else ('done' if self.changed > changed or self.duplicates > duplicates
                                else ('not_processed' if self.cancelled else 'unchanged')))
                self.emit({'type': 'status', 'path': str(source), 'phase': 'file', 'status': status})
            self.emit({'type': 'progress', 'phase': 'file', 'current': index, 'total': total, 'name': source.name})


def collect_files(paths, recursive=True):
    files = set()
    for path in paths:
        if not path.exists():
            raise FileNotFoundError(path)
        candidates = (path.rglob('*') if recursive else path.iterdir()) if path.is_dir() else [path]
        for candidate in candidates:
            if (candidate.is_file() and not candidate.is_symlink()
                    and candidate.suffix.lower() in FONT_SUFFIXES
                    and not any(part.startswith('.') or part.casefold() in {'bak', 'descartados'} for part in candidate.parts)):
                files.add(candidate.resolve())
    # Snapshot before mutation; extraction and renames do not affect traversal.
    return sorted(files, key=lambda path: str(path).casefold())


def main(argv=None):
    # Windows redirected stdout otherwise defaults to a legacy code page.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(prog='aoni-font-renamer', description='Rename fonts using internal names. Preview by default; distinct files are never overwritten.')
    from importlib.metadata import version, PackageNotFoundError
    try:
        installed_version = version('aoni-font-renamer')
    except PackageNotFoundError:
        installed_version = PACKAGE_VERSION
    parser.add_argument('--version', action='version', version=f'Aoni Font Renamer {installed_version} (aoni_font_renamer)')
    parser.add_argument('files', nargs='*', type=Path)
    parser.add_argument('--apply', action='store_true', help='Apply renames, extraction, duplicate removal and optional operations')
    parser.add_argument('--quarantine-invalid', action='store_true', help='Move empty files or files with unrecognized font signatures to sibling DESCARTADOS folders; preview unless --apply')
    parser.add_argument('--keep-duplicates', action='store_true', help='Keep byte-identical duplicates with numbered filenames')
    parser.add_argument('--no-transliterate', action='store_true', help='Use only the original internal name')
    parser.add_argument('--dry-run', action='store_true', help='Explicit preview; cannot be combined with --apply')
    parser.add_argument('--normalize-internal', action='store_true', help='Also clean internal display names; --apply creates backups in a BAK subfolder')
    parser.add_argument('--no-recursive', action='store_true', help='Process only files directly inside the supplied folders without descending into subfolders')
    parser.add_argument('--manifest', type=Path, metavar='PATH', help='Write a JSON manifest of applied operations for SHA-256 verified --undo')
    parser.add_argument('--undo', type=Path, metavar='PATH', help='Revert operations recorded in a JSON manifest (preview unless --apply)')
    parser.add_argument('--log', nargs='?', type=Path,
                        const=Path(f'aoni_font_renamer[{datetime.now().astimezone().date().isoformat()}].log'),
                        metavar='PATH',
                        help='Append all output to a UTF-8 log; without PATH use aoni_font_renamer[YYYY-MM-DD].log in the current folder')
    parser.add_argument('--cancel-file', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--gui-events', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.apply and args.dry_run:
        parser.error('--apply and --dry-run cannot be combined')
    if args.undo is not None:
        if args.files or args.manifest is not None:
            parser.error('--undo cannot be combined with input paths or --manifest')
    elif not args.files:
        parser.error('the following arguments are required: files')
    if args.manifest is not None:
        if args.manifest.suffix.lower() in FONT_SUFFIXES or args.manifest.name.lower().endswith('.original.bak') or args.manifest.is_symlink():
            parser.error('--manifest must not point to a font, normalization backup or symlink')
    # Capture stdout before text_log wraps it so GUI_EVENT lines stay out of log files.
    event_stream = sys.stdout
    on_event = None
    if args.gui_events:
        def emit_event(payload):
            event_stream.write('GUI_EVENT: ' + json.dumps(payload, ensure_ascii=False) + '\n')
            event_stream.flush()
        on_event = emit_event
    if args.log is not None:
        if args.log.suffix.lower() in FONT_SUFFIXES or args.log.name.lower().endswith('.original.bak') or args.log.is_symlink():
            parser.error('--log must not point to a font, normalization backup or symlink')
        if any(same_path(args.log, path) for path in args.files):
            parser.error('--log must differ from the input paths')
        try:
            logfile = args.log.open('a', encoding='utf-8')
        except OSError as exc:
            parser.error(f'Cannot open log; no fonts changed: {exc}')
        with logfile, text_log(logfile, list(argv) if argv is not None else sys.argv[1:]):
            result = run_command(args, parser, on_event=on_event)
            print(f'EXIT STATUS: {result}')
            return result
    return run_command(args, parser, on_event=on_event)


def run_command(args, parser, on_event=None):
    if args.undo is not None:
        try:
            _, errors = undo_manifest(args.undo, apply=args.apply)
        except Exception as exc:
            parser.error(str(exc))
        return 1 if errors else 0
    try:
        files = collect_files(args.files, recursive=not args.no_recursive)
    except OSError as exc:
        parser.error(str(exc))
    cancel_requested = args.cancel_file.exists if args.cancel_file is not None else None
    manifest = RunManifest() if args.apply and args.manifest is not None else None
    renamer = Renamer(args.apply, args.keep_duplicates, not args.no_transliterate, cancel_requested,
                      quarantine_invalid=args.quarantine_invalid, on_event=on_event, manifest=manifest)
    print('APPLY' if args.apply else 'PREVIEW: no files will be changed. Use --apply to apply.')
    renamer.process(files)
    if args.normalize_internal and not renamer.should_cancel():
        normalized = normalize_retained_names(renamer)
        print(f'{normalized} fonts with internal name changes.')
    if manifest is not None and manifest.operations:
        try:
            manifest.save(args.manifest)
            print(f'MANIFEST: {args.manifest}')
        except OSError as exc:
            renamer.errors += 1
            print(f'ERROR (manifest not saved): {args.manifest}: {exc}')
    print(f'{renamer.changed} changes, {renamer.duplicates} byte-identical duplicates, {renamer.errors} errors.')
    renamer.emit({'type': 'summary', 'changes': renamer.changed, 'duplicates': renamer.duplicates,
                  'quarantined': renamer.quarantined, 'errors': renamer.errors})
    if renamer.cancelled:
        print('CANCELLED: stopped between fonts; completed changes remain.')
        return 130
    return 1 if renamer.errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
