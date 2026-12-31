# Third-party components

Aoni Font Renamer is MIT-licensed. Its font-renaming engine originated from MIT-licensed work by Jay Soren / Futuremotion (`font-rename-fm`) and Wu Haotian (`whtsky/font-rename`); their copyright notices are preserved in `LICENSE`.

The Windows portable distribution also includes:

- **PySide6, Qt Essentials and Shiboken**: upstream LGPL/GPL/commercial licensing as specified in their accompanying notices. This distribution uses the applicable open-source LGPL terms and keeps Qt shared libraries dynamically linked and replaceable. Unused Qt Addons, PDF, WebEngine, QML, Quick, Multimedia and 3D modules are excluded from the portable Windows package via PyInstaller. Source and licensing: https://code.qt.io/cgit/pyside/pyside-setup.git/ and https://www.qt.io/licensing/open-source-lgpl-obligations
- **fontTools**: upstream MIT license. Source: https://github.com/fonttools/fonttools
- **AnyAscii**: upstream ISC license. Source: https://github.com/anyascii/anyascii
- **faust-cchardet**: upstream notices, including the Mozilla charset detector components. Source: https://github.com/faust-streaming/cChardet
- **Brotli**: upstream MIT license. Source: https://github.com/google/brotli
- **CPython**: Python Software Foundation license. Source: https://www.python.org/downloads/source/
- **OpenSSL, bzip2, libffi, Zstandard and other libraries shipped with CPython**: licenses included in the CPython license file.
- **Microsoft Visual C++ runtime**: redistributed under Microsoft's terms for that runtime.
- **PyInstaller bootloader**: GPL with the bootloader distribution exception. Source: https://github.com/pyinstaller/pyinstaller

Corresponding source for the exact Qt and PySide6 versions listed in `licenses/inventory.json` is published by The Qt Company at https://download.qt.io/official_releases/qt/ and https://download.qt.io/official_releases/QtForPython/pyside6/. Source for `faust-cchardet` (MPL-1.1) is available at https://pypi.org/project/faust-cchardet/#files.

The build copies the installed packages' license texts and versions to `licenses/`. This repository's MIT license does not replace those licenses. Users may replace compatible dynamic libraries; the package is not designed to prevent modification or debugging of LGPL components. No font files are bundled.
