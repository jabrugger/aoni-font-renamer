"""GUI integration with the Aoni Font Renamer engine."""
import json
import sys
from aoni_font_renamer import rename as engine


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    gui_events = '--gui-events' in arguments
    recursive = '--no-recursive' not in arguments
    arguments = [a for a in arguments if a not in ('--no-recursive', '--gui-events')]
    original_collect = engine.collect_files
    original_process = engine.Renamer.process
    original_normalize = engine.normalize_retained_names

    def event(path, phase, status):
        print('GUI_EVENT: ' + json.dumps({'path': str(path), 'phase': phase, 'status': status}, ensure_ascii=False), flush=True)

    def progress(phase, current, total, name=''):
        print('GUI_EVENT: ' + json.dumps({'type': 'progress', 'phase': phase, 'current': current, 'total': total, 'name': name}, ensure_ascii=False), flush=True)

    def process(renamer, paths):
        total = len(paths)
        progress('file', 0, total)
        for index, source in enumerate(paths, 1):
            if renamer.should_cancel():
                break
            progress('file', index - 1, total, source.name)
            if renamer.apply:
                event(source, 'file', 'processing')
            errors, changed, duplicates = renamer.errors, renamer.changed, renamer.duplicates
            original_process(renamer, [source])
            if renamer.apply:
                status = ('error' if renamer.errors > errors
                          else ('done' if renamer.changed > changed or renamer.duplicates > duplicates
                                else ('not_processed' if renamer.cancelled else 'unchanged')))
                event(source, 'file', status)
            progress('file', index, total, source.name)

    def normalize(renamer):
        reserved = renamer.reserved
        items = [(key, ref) for key, ref in reserved.items()
                 if ref.path.parent.name.casefold() != 'descartados'
                 and ref.path.suffix.lower() in engine.SINGLE_FONT_SUFFIXES]
        total = len(items)
        count = 0
        progress('internal', 0, total)
        try:
            for index, (key, ref) in enumerate(items, 1):
                if renamer.should_cancel():
                    break
                progress('internal', index - 1, total, ref.path.name)
                renamer.reserved = {key: ref}
                if renamer.apply:
                    event(ref.path, 'internal', 'processing')
                errors = renamer.errors
                normalized = original_normalize(renamer)
                count += normalized
                if renamer.apply:
                    event(ref.path, 'internal', 'error' if renamer.errors > errors else ('done' if normalized else 'unchanged'))
                progress('internal', index, total, ref.path.name)
        finally:
            renamer.reserved = reserved
        return count

    def collect(paths):
        if recursive:
            return original_collect(paths)
        candidates = []
        for path in paths:
            candidates.extend([p for p in path.iterdir() if p.is_file()] if path.is_dir() else [path])
        return original_collect(candidates)

    if gui_events:
        engine.Renamer.process = process
        engine.normalize_retained_names = normalize
    engine.collect_files = collect
    try:
        return engine.main(arguments)
    finally:
        engine.collect_files = original_collect
        engine.Renamer.process = original_process
        engine.normalize_retained_names = original_normalize


if __name__ == '__main__':
    raise SystemExit(main())
