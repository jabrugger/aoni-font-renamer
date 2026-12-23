"""Run manifest recording and SHA-256 verified rollback (undo)."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from . import __version__
from .logging_utils import local_timestamp
from .names import FONT_SUFFIXES
from .timestamps import FileDates


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _safe_move_exclusive(source, target):
    if os.name == 'nt':
        source.rename(target)
    else:
        os.link(source, target)
        try:
            source.unlink()
        except Exception:
            target.unlink()
            raise


def _remove_if_empty(folder):
    try:
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    except OSError:
        pass


class RunManifest:
    """Record applied mutations so a run can be safely verified and undone."""
    def __init__(self):
        self.operations = []

    def record(self, op, **fields):
        entry = {'op': op}
        entry.update(fields)
        self.operations.append(entry)

    def save(self, path):
        path = Path(path)
        if (path.suffix.lower() in FONT_SUFFIXES
                or path.name.lower().endswith('.original.bak')
                or path.is_symlink()):
            raise ValueError(f'Unsafe manifest path: {path}')
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            'schema_version': 1,
            'created_at': local_timestamp(),
            'version': __version__,
            'operations': self.operations,
        }
        data = (json.dumps(payload, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
                temp_path = Path(output.name)
                output.write(data)
            os.replace(temp_path, path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)


def undo_manifest(manifest_path, apply=False):
    """Reverse recorded operations in LIFO order, verifying SHA-256 before every write."""
    manifest_path = Path(manifest_path)
    payload = json.loads(manifest_path.read_text(encoding='utf-8'))
    if payload.get('schema_version') != 1 or not isinstance(payload.get('operations'), list):
        raise ValueError(f'Unsupported manifest format: {manifest_path}')
    print('UNDO APPLY' if apply else 'UNDO PREVIEW: no files will be changed. Use --apply to apply.')
    restored = 0
    errors = 0
    # Track simulated file states during preview so chained steps (e.g.
    # rename -> duplicate -> normalize) validate accurately without touching disk.
    virtual = {}

    def vkey(path):
        return os.path.normcase(str(path))

    def exists_virtually(path):
        if not apply and vkey(path) in virtual:
            return virtual[vkey(path)] is not None
        return path.exists() or path.is_symlink()

    def matches_sha(path, expected_sha):
        if not apply and vkey(path) in virtual:
            return virtual[vkey(path)] == expected_sha
        if not path.is_file() or path.is_symlink():
            return False
        return _sha256_bytes(path.read_bytes()) == expected_sha

    for entry in reversed(payload['operations']):
        op = entry.get('op')
        try:
            if op == 'normalize':
                path = Path(entry['path'])
                backup = Path(entry['backup'])
                if not backup.is_file() or backup.is_symlink():
                    raise FileNotFoundError(f'Backup missing: {backup}')
                if not path.is_file() or path.is_symlink():
                    raise FileNotFoundError(f'Font missing: {path}')
                original_bytes = backup.read_bytes()
                current_bytes = path.read_bytes()
                if _sha256_bytes(original_bytes) != entry['original_sha256']:
                    raise RuntimeError(f'Backup content changed; skipped: {backup}')
                if _sha256_bytes(current_bytes) != entry['normalized_sha256']:
                    raise RuntimeError(f'Font modified since normalization; skipped: {path}')
                print(f'UNDO NORMALIZE:\n  FILE: {path.name}\n  FOLDER: {path.parent}')
                if apply:
                    dates = FileDates.from_dict(entry.get('original_dates'))
                    temp_path = None
                    try:
                        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
                            temp_path = Path(output.name)
                            output.write(original_bytes)
                        if dates is not None:
                            dates.restore(temp_path)
                        os.replace(temp_path, path)
                    finally:
                        if temp_path is not None:
                            temp_path.unlink(missing_ok=True)
                    backup.unlink()
                    _remove_if_empty(backup.parent)
                else:
                    virtual[vkey(path)] = entry['original_sha256']
                    virtual[vkey(backup)] = None
                restored += 1
            elif op == 'rename':
                source = Path(entry['source'])
                target = Path(entry['target'])
                if not exists_virtually(target):
                    raise FileNotFoundError(f'Renamed file missing: {target}')
                if exists_virtually(source):
                    raise FileExistsError(f'Original path already occupied; skipped: {source}')
                if not matches_sha(target, entry['sha256']):
                    raise RuntimeError(f'File modified since rename; skipped: {target}')
                print(f'UNDO RENAME:\n  CURRENT: {target.name!r}\n  RESTORE: {source.name!r}\n  FOLDER: {source.parent}')
                if apply:
                    _safe_move_exclusive(target, source)
                else:
                    virtual[vkey(target)] = None
                    virtual[vkey(source)] = entry['sha256']
                restored += 1
            elif op == 'discard':
                source = Path(entry['source'])
                target = Path(entry['target'])
                if not exists_virtually(target):
                    raise FileNotFoundError(f'Discarded file missing: {target}')
                if exists_virtually(source):
                    raise FileExistsError(f'Original path already occupied; skipped: {source}')
                if not matches_sha(target, entry['sha256']):
                    raise RuntimeError(f'File modified since discard; skipped: {target}')
                print(f'UNDO DISCARD:\n  CURRENT: {target.name!r}\n  RESTORE: {source.name!r}\n  FOLDER: {source.parent}')
                if apply:
                    _safe_move_exclusive(target, source)
                    _remove_if_empty(target.parent)
                else:
                    virtual[vkey(target)] = None
                    virtual[vkey(source)] = entry['sha256']
                restored += 1
            elif op == 'extract':
                target = Path(entry['target'])
                collection = Path(entry['collection'])
                if not collection.is_file():
                    raise FileNotFoundError(f'Original collection missing; extracted font kept: {collection}')
                if not exists_virtually(target):
                    raise FileNotFoundError(f'Extracted file missing: {target}')
                if not matches_sha(target, entry['sha256']):
                    raise RuntimeError(f'Extracted file modified; skipped: {target}')
                print(f'UNDO EXTRACT:\n  REMOVE: {target.name!r}\n  FOLDER: {target.parent}')
                if apply:
                    target.unlink()
                else:
                    virtual[vkey(target)] = None
                restored += 1
            elif op == 'duplicate':
                source = Path(entry['source'])
                if exists_virtually(source):
                    raise FileExistsError(f'Original path already occupied; skipped: {source}')
                candidates = []
                for key in ('keep', 'keep_target'):
                    if entry.get(key):
                        candidates.append(Path(entry[key]))
                if apply:
                    data = None
                    for candidate in candidates:
                        if candidate.is_file() and not candidate.is_symlink():
                            candidate_bytes = candidate.read_bytes()
                            if _sha256_bytes(candidate_bytes) == entry['sha256']:
                                data = candidate_bytes
                                break
                    if data is None:
                        raise RuntimeError(f'Matching kept copy not found for duplicate: {source}')
                    source.parent.mkdir(parents=True, exist_ok=True)
                    with source.open('xb') as output:
                        output.write(data)
                    dates = FileDates.from_dict(entry.get('original_dates'))
                    if dates is not None:
                        dates.restore(source)
                else:
                    if not any(matches_sha(candidate, entry['sha256']) for candidate in candidates):
                        raise RuntimeError(f'Matching kept copy not found for duplicate: {source}')
                    virtual[vkey(source)] = entry['sha256']
                print(f'UNDO DUPLICATE:\n  RESTORE: {source.name!r}\n  FOLDER: {source.parent}')
                restored += 1
            else:
                raise ValueError(f'Unknown manifest operation: {op!r}')
        except Exception as exc:
            errors += 1
            print(f'ERROR (undo skipped): {exc}')
    print(f'{restored} restored, {errors} errors.')
    return restored, errors
