"""Write-ahead run journal and SHA-256 verified rollback (undo).

Each operation is written to disk *before* it is performed, so a killed process
or a power cut never leaves a change without a record. The file is JSON Lines:
a header, then one line per operation, per aborted operation and per undone one.
"""
import contextlib
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import tempfile

from . import __version__
from .logging_utils import local_timestamp
from .names import FONT_SUFFIXES
from .timestamps import FileDates

JOURNAL_SCHEMA = 2
TEMP_PREFIX = '.aoni-tmp-'
MANIFEST_PATTERN = 'aoni_manifest_*.json'


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def write_temp(folder, data):
    """Write data durably to a new temporary file in folder and return its path."""
    path = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, prefix=TEMP_PREFIX, delete=False) as output:
            path = Path(output.name)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
    except BaseException:
        if path is not None:
            path.unlink(missing_ok=True)
        raise
    return path


def safe_move_exclusive(source, target):
    """Move without ever overwriting an existing target."""
    if os.name == 'nt':
        source.rename(target)
    else:
        os.link(source, target)
        try:
            source.unlink()
        except Exception:
            target.unlink()
            raise


def create_exclusive(target, data, dates=None):
    """Create a new file that is either complete or absent, never half written."""
    temp_path = write_temp(target.parent, data)
    try:
        safe_move_exclusive(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)
    if dates is not None:
        try:
            # After the move: Windows may reuse a recently deleted name's creation time.
            dates.restore(target)
        except Exception:
            target.unlink()
            raise


def _remove_if_empty(folder):
    try:
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    except OSError:
        pass


def _line(payload):
    return (json.dumps(payload, ensure_ascii=False) + '\n').encode('utf-8', 'surrogatepass')


def _append(path, payload):
    with path.open('r+b') as stream:
        content = stream.read()
        # Drop a line cut short by an earlier crash before adding a new one.
        size = content.rfind(b'\n') + 1
        stream.seek(size)
        stream.truncate()
        try:
            stream.write(_line(payload))
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.truncate(size)
            raise


class RunManifest:
    """Record each mutation before it happens so a run can be verified and undone."""
    def __init__(self, path, folders=()):
        self.path = Path(path)
        if (self.path.suffix.lower() in FONT_SUFFIXES
                or self.path.name.lower().endswith('.original.bak')
                or self.path.is_symlink()):
            raise ValueError(f'Unsafe manifest path: {self.path}')
        self.folders = [str(folder) for folder in folders]
        self.operations = []

    def record(self, op, **fields):
        entry = {'op': op, 'id': len(self.operations) + 1}
        entry.update(fields)
        if self.operations:
            _append(self.path, entry)
        else:
            # Created on the first operation: a run that changes nothing leaves no file.
            header = {'schema_version': JOURNAL_SCHEMA, 'created_at': local_timestamp(),
                      'version': __version__, 'folders': self.folders}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = write_temp(self.path.parent, _line(header) + _line(entry))
            try:
                os.replace(temp_path, self.path)
            finally:
                temp_path.unlink(missing_ok=True)
        self.operations.append(entry)
        return entry['id']

    @contextlib.contextmanager
    def operation(self, op, **fields):
        """Record the intent, run the block, and withdraw the record if the block fails."""
        number = self.record(op, **fields)
        try:
            yield
        except Exception:
            # A kill or Ctrl+C keeps the record: undo checks what really happened.
            with contextlib.suppress(OSError):
                _append(self.path, {'aborted': number})
            raise


@dataclass
class Manifest:
    path: Path
    schema: int
    header: dict
    operations: list
    undone: set

    def pending(self):
        return [entry for entry in self.operations if entry.get('id') is None or entry['id'] not in self.undone]


def load_manifest(path):
    """Read a journal, or the single-document format written by earlier builds."""
    path = Path(path)
    content = path.read_bytes()
    lines = content.split(b'\n')
    try:
        header = json.loads(lines[0].decode('utf-8', 'surrogatepass'))
    except ValueError:
        header = None
    if isinstance(header, dict) and header.get('schema_version') == JOURNAL_SCHEMA:
        operations, aborted, undone = [], set(), set()
        # The last element is empty, or a line cut short before its operation ran.
        for line in lines[1:-1]:
            entry = json.loads(line.decode('utf-8', 'surrogatepass'))
            if 'aborted' in entry:
                aborted.add(entry['aborted'])
            elif 'undone' in entry:
                undone.add(entry['undone'])
            else:
                operations.append(entry)
        operations = [entry for entry in operations if entry.get('id') not in aborted]
        return Manifest(path, JOURNAL_SCHEMA, header, operations, undone)
    payload = json.loads(content.decode('utf-8'))
    if (not isinstance(payload, dict) or payload.get('schema_version') != 1
            or not isinstance(payload.get('operations'), list)):
        raise ValueError(f'Unsupported manifest format: {path}')
    return Manifest(path, 1, payload, payload['operations'], set())


def latest_pending_manifest(folder):
    """The newest run in folder if it still has something to undo, else None."""
    try:
        for path in sorted(Path(folder).glob(MANIFEST_PATTERN), reverse=True):
            manifest = load_manifest(path)
            if not manifest.operations:
                continue  # Every operation failed: that run changed nothing.
            # Older runs are never offered in place of the latest one.
            return manifest if manifest.schema == JOURNAL_SCHEMA and manifest.pending() else None
    except (OSError, ValueError, TypeError):
        return None
    return None


def undo_manifest(manifest_path, apply=False):
    """Reverse recorded operations in LIFO order, verifying SHA-256 before every write."""
    manifest = load_manifest(manifest_path)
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

    def unchanged(path):
        # Recorded, but the run stopped before doing it (or an undo already did).
        print(f'UNDO SKIP (already as before):\n  FILE: {path.name}\n  FOLDER: {path.parent}')

    for entry in reversed(manifest.pending()):
        op = entry.get('op')
        changed = True
        try:
            if op == 'normalize':
                path = Path(entry['path'])
                backup = Path(entry['backup'])
                if matches_sha(path, entry['original_sha256']):
                    changed = False
                    unchanged(path)
                    if apply and backup.is_file() and not backup.is_symlink():
                        # Remove our leftover backup, complete or cut short.
                        if path.read_bytes().startswith(backup.read_bytes()):
                            backup.unlink()
                            _remove_if_empty(backup.parent)
                else:
                    if not backup.is_file() or backup.is_symlink():
                        raise FileNotFoundError(f'Backup missing: {backup}')
                    if not path.is_file() or path.is_symlink():
                        raise FileNotFoundError(f'Font missing: {path}')
                    original_bytes = backup.read_bytes()
                    if _sha256_bytes(original_bytes) != entry['original_sha256']:
                        raise RuntimeError(f'Backup content changed; skipped: {backup}')
                    if _sha256_bytes(path.read_bytes()) != entry['normalized_sha256']:
                        raise RuntimeError(f'Font modified since normalization; skipped: {path}')
                    print(f'UNDO NORMALIZE:\n  FILE: {path.name}\n  FOLDER: {path.parent}')
                    if apply:
                        dates = FileDates.from_dict(entry.get('original_dates'))
                        temp_path = write_temp(path.parent, original_bytes)
                        try:
                            if dates is not None:
                                dates.restore(temp_path)
                            os.replace(temp_path, path)
                        finally:
                            temp_path.unlink(missing_ok=True)
                        backup.unlink()
                        _remove_if_empty(backup.parent)
                    else:
                        virtual[vkey(path)] = entry['original_sha256']
                        virtual[vkey(backup)] = None
            elif op in ('rename', 'discard'):
                source = Path(entry['source'])
                target = Path(entry['target'])
                in_place = matches_sha(source, entry['sha256'])
                if in_place and not exists_virtually(target):
                    changed = False
                    unchanged(source)
                    if apply and op == 'discard':
                        _remove_if_empty(target.parent)
                elif in_place and target.is_file() and not target.is_symlink() and os.path.samefile(source, target):
                    # POSIX move stopped between linking the new name and removing the old one.
                    print(f'UNDO {op.upper()}:\n  REMOVE EXTRA LINK: {target.name!r}\n  FOLDER: {target.parent}')
                    if apply:
                        target.unlink()
                        if op == 'discard':
                            _remove_if_empty(target.parent)
                else:
                    label = 'Renamed' if op == 'rename' else 'Discarded'
                    if not exists_virtually(target):
                        raise FileNotFoundError(f'{label} file missing: {target}')
                    if exists_virtually(source):
                        raise FileExistsError(f'Original path already occupied; skipped: {source}')
                    if not matches_sha(target, entry['sha256']):
                        raise RuntimeError(f'File modified since {op}; skipped: {target}')
                    print(f'UNDO {op.upper()}:\n  CURRENT: {target.name!r}\n  RESTORE: {source.name!r}\n  FOLDER: {source.parent}')
                    if apply:
                        safe_move_exclusive(target, source)
                        if op == 'discard':
                            _remove_if_empty(target.parent)
                    else:
                        virtual[vkey(target)] = None
                        virtual[vkey(source)] = entry['sha256']
            elif op == 'extract':
                target = Path(entry['target'])
                collection = Path(entry['collection'])
                if not exists_virtually(target):
                    changed = False
                    unchanged(target)
                else:
                    if not collection.is_file():
                        raise FileNotFoundError(f'Original collection missing; extracted font kept: {collection}')
                    if not matches_sha(target, entry['sha256']):
                        raise RuntimeError(f'Extracted file modified; skipped: {target}')
                    print(f'UNDO EXTRACT:\n  REMOVE: {target.name!r}\n  FOLDER: {target.parent}')
                    if apply:
                        target.unlink()
                    else:
                        virtual[vkey(target)] = None
            elif op == 'duplicate':
                source = Path(entry['source'])
                if matches_sha(source, entry['sha256']):
                    changed = False
                    unchanged(source)
                else:
                    if exists_virtually(source):
                        raise FileExistsError(f'Original path already occupied; skipped: {source}')
                    candidates = [Path(entry[key]) for key in ('keep', 'keep_target') if entry.get(key)]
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
                        create_exclusive(source, data, FileDates.from_dict(entry.get('original_dates')))
                    else:
                        if not any(matches_sha(candidate, entry['sha256']) for candidate in candidates):
                            raise RuntimeError(f'Matching kept copy not found for duplicate: {source}')
                        virtual[vkey(source)] = entry['sha256']
                    print(f'UNDO DUPLICATE:\n  RESTORE: {source.name!r}\n  FOLDER: {source.parent}')
            else:
                raise ValueError(f'Unknown manifest operation: {op!r}')
            restored += changed
            if apply and manifest.schema == JOURNAL_SCHEMA:
                _append(manifest.path, {'undone': entry['id']})
        except Exception as exc:
            errors += 1
            print(f'ERROR (undo skipped): {exc}')
    print(f'{restored} restored, {errors} errors.')
    return restored, errors
