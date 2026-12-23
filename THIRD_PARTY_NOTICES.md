# Third-party components

Aoni Font Renamer is MIT-licensed. Its font-renaming engine originated from MIT-licensed work by Jay Soren / Futuremotion (`font-rename-fm`) and upstream contributors (`whtsky/font-rename`), preserved here in `LICENSE`.

The Windows portable distribution also includes:

- **PySide6, Qt Essentials and Shiboken**: upstream LGPL/GPL/commercial licensing as specified in their accompanying notices. This distribution uses the applicable open-source LGPL terms and keeps Qt shared libraries dynamically linked and replaceable. Unused Qt Addons, PDF, WebEngine, QML, Quick, Multimedia and 3D modules are excluded from the portable Windows package via PyInstaller. Source and licensing: https://code.qt.io/cgit/pyside/pyside-setup.git/ and https://www.qt.io/licensing/open-source-lgpl-obligations
- **fontTools**: upstream MIT license. Source: https://github.com/fonttools/fonttools
- **AnyAscii**: upstream ISC license. Source: https://github.com/anyascii/anyascii
- **faust-cchardet**: upstream notices, including the Mozilla charset detector components. Source: https://github.com/faust-streaming/cChardet
- **Brotli**: upstream MIT license. Source: https://github.com/google/brotli
- **CPython**: Python Software Foundation license. Source: https://www.python.org/downloads/source/
- **PyInstaller bootloader**: GPL with the bootloader distribution exception. Source: https://github.com/pyinstaller/pyinstaller

The build copies the installed packages' license texts and versions to `licenses/`. This repository's MIT license does not replace those licenses. Users may replace compatible dynamic libraries; the package is not designed to prevent modification or debugging of LGPL components. No font files are bundled.
