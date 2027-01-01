"""Build a portable Windows directory with a separate, console-capable engine."""
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
ASSETS = ROOT / 'aoni_font_renamer' / 'gui' / 'assets'


# PyInstaller still collects these through Qt plugins even with the module
# excludes below. Qt Virtual Keyboard is GPL/commercial only (no LGPL), and the
# application uses none of them, so they must not be distributed.
UNUSED_QT = (
    'Qt6VirtualKeyboard.dll', 'plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll',
    'Qt6Pdf.dll', 'plugins/imageformats/qpdf.dll',
    'Qt6Qml.dll', 'Qt6QmlMeta.dll', 'Qt6QmlModels.dll', 'Qt6QmlWorkerScript.dll', 'Qt6Quick.dll',
    'Qt6Network.dll', 'plugins/generic/qtuiotouchplugin.dll', 'Qt6OpenGL.dll', 'opengl32sw.dll',
)


def build(name, script, extra):
    # Unrelated tools on PATH can supply incompatible DLLs with the same name
    # (for example Poppler's ICU instead of Windows' ICU used by Qt).
    windows = Path(os.environ.get('WINDIR', 'C:/Windows'))
    environment = dict(os.environ)
    environment['PATH'] = os.pathsep.join(str(p) for p in (
        Path(sys.executable).parent, Path(sys.base_prefix),
        Path(sys.base_prefix)/'DLLs', windows/'System32', windows))
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--clean', '--noconfirm', '--onedir',
                    '--name', name, '--distpath', str(DIST),
                    '--workpath', str(ROOT/'build'/name), '--specpath', str(ROOT/'build'),
                    *extra, str(ROOT/script)], cwd=ROOT, env=environment, check=True)


def main():
    if sys.platform != 'win32':
        raise SystemExit('The Windows package must be built on Windows.')
    from PySide6.QtCore import QLibraryInfo
    translation = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))/'qtbase_es.qm'
    if not translation.is_file():
        raise RuntimeError('Missing Spanish Qt translations')
    excludes = [
        'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick',
        'PySide6.QtPdf', 'PySide6.QtPdfWidgets',
        'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets',
        'PySide6.Qt3DCore', 'PySide6.Qt3DRender',
        'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
        'PySide6.QtNetwork', 'PySide6.QtSql', 'PySide6.QtTest',
        'PySide6.QtDBus', 'PySide6.QtPrintSupport', 'PySide6.QtXml',
        'PySide6.QtOpenGL', 'PySide6.QtOpenGLWidgets',
    ]
    exclude_args = [arg for mod in excludes for arg in ('--exclude-module', mod)]
    build('AoniFontRenamer', 'launch_gui.py', ['--windowed', '--copy-metadata', 'aoni-font-renamer',
          '--add-data', str(translation)+';translations',
          '--icon', str(ASSETS/'aoni-font-renamer.ico'), '--add-data', str(ASSETS)+';assets',
          *exclude_args])
    build('AoniFontRenamerWorker', 'launch_worker.py', ['--console', '--collect-data', 'anyascii',
          '--collect-submodules', 'fontTools.ttLib.tables', '--hidden-import', 'fontTools.cffLib', '--hidden-import', 'brotli'])
    app = DIST/'AoniFontRenamer'
    for relative in UNUSED_QT:
        (app/'_internal'/'PySide6'/relative).unlink(missing_ok=True)
    worker = app/'worker'
    shutil.copytree(DIST/'AoniFontRenamerWorker', worker, dirs_exist_ok=True)
    shutil.copy2(ROOT/'LICENSE', app/'LICENSE')
    for document in ('README.md', 'README.es.md', 'CHANGELOG.md', 'CHANGELOG.es.md',
                     'VERSIONING.md', 'SECURITY.md', 'CONTRIBUTING.md'):
        shutil.copy2(ROOT/document, app/document)
    shutil.copy2(ROOT/'THIRD_PARTY_NOTICES.md', app/'THIRD_PARTY_NOTICES.md')
    notices = app/'licenses'
    notices.mkdir(exist_ok=True)
    shutil.copytree(ROOT/'third_party_licenses', notices/'upstream', dirs_exist_ok=True)
    inventory = {}
    for name in ('PySide6', 'PySide6_Essentials', 'shiboken6',
                 'aoni-font-renamer', 'fonttools', 'anyascii', 'faust-cchardet', 'Brotli', 'pyinstaller'):
        dist = importlib.metadata.distribution(name)
        inventory[name] = {'version':dist.version, 'license':dist.metadata.get('License-Expression', dist.metadata.get('License', 'See included license texts'))}
        for entry in dist.files or []:
            if any(token in entry.name.casefold() for token in ('license', 'licence', 'copying')) and entry.suffix.lower() in {'.txt', '.md', '', '.rst'}:
                source = Path(dist.locate_file(entry))
                if source.is_file():
                    target = notices/name/Path(str(entry)).name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
    python_license = Path(sys.base_prefix)/'LICENSE.txt'
    if python_license.is_file():
        shutil.copy2(python_license, notices/'CPython-LICENSE.txt')
    (notices/'inventory.json').write_text(json.dumps(inventory, indent=2), encoding='utf-8')
    from aoni_font_renamer import __version__
    archive = shutil.make_archive(str(DIST/f'AoniFontRenamer-{__version__}-windows-x64'), 'zip', DIST, 'AoniFontRenamer')
    print(archive)


if __name__ == '__main__':
    main()
