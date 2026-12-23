"""Read-only release dependency review against PyPI; never install packages."""
import argparse
import concurrent.futures
import importlib.metadata
import json
from pathlib import Path
import platform
import subprocess
import sys
from datetime import datetime
from urllib.request import urlopen


def inspect_package(name):
    row = {'name': name, 'source': f'https://pypi.org/project/{name}/'}
    try:
        row['installed'] = importlib.metadata.version(name)
        with urlopen(f'https://pypi.org/pypi/{name}/json', timeout=15) as response:
            data = json.load(response)
        row['latest'] = data['info']['version']
        row['review_required'] = row['installed'] != row['latest']
    except Exception as error:
        row['error'] = str(error)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gui', action='store_true', help='Also review Qt and the EXE packager')
    parser.add_argument('--output', type=Path, default=Path('reports/dependency-review.json'))
    args = parser.parse_args()
    names = ['fonttools', 'faust-cchardet', 'anyascii', 'Brotli']
    if args.gui:
        names += ['PySide6', 'PySide6_Essentials', 'PySide6_Addons', 'shiboken6', 'pyinstaller']
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(inspect_package, names))
    check = subprocess.run([sys.executable, '-m', 'pip', 'check'], capture_output=True, text=True)
    report = {
        'checked_at': datetime.now().isoformat(timespec='seconds'),
        'python': platform.python_version(), 'platform': platform.platform(),
        'dependencies': rows,
        'installed_inventory': {d.metadata['Name']: d.version for d in importlib.metadata.distributions()},
        'pip_check': {'exit_code': check.returncode, 'output': check.stdout + check.stderr},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for row in rows:
        print(f"{row['name']}: " + (f"ERROR: {row['error']}" if 'error' in row else
              f"installed={row['installed']}, PyPI={row['latest']}" +
              ('; REVIEW REQUIRED' if row['review_required'] else '; current')))
    print(check.stdout + check.stderr, end='')
    print(f'Report: {args.output}')
    # An available update is for review, not a forced upgrade. Failed queries
    # must not be mistaken for a successful, up-to-date check.
    return 2 if any('error' in row for row in rows) else (1 if check.returncode else 0)


if __name__ == '__main__':
    raise SystemExit(main())
