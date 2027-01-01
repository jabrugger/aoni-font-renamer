# Changelog

[Español](CHANGELOG.es.md)

## 0.5.0 Beta 2 (`0.5.0b2`)

- The undo record is written before each operation instead of at the end of the run, so a killed or interrupted run can be undone. It is now a JSON Lines journal; records from 0.5.0 Beta 1 builds still work with `--undo`.
- Undo can be run again after being interrupted, and skips operations that never happened.
- **Undo last** is also offered after reopening the app, and its confirmation shows the date, folder and number of operations.
- Folders above the chosen one no longer exclude everything when named `BAK`, `DESCARTADOS` or starting with a dot.
- The installed wheel includes the interface assets, now in `aoni_font_renamer/gui/assets/`.
- The Results detail panel no longer repeats the selected file's block.

## 0.5.0 Beta 1 (`0.5.0b1`)

### Release preparation

- Exclude unused Qt libraries and plugins from the Windows package, including Qt Virtual Keyboard, which is not offered under the LGPL.
- Add the missing copyright notice for Wu Haotian (`whtsky/font-rename`).
- Correct the confirmation message about what can be undone.
- The About dialog links to the product page; documentation in English and Spanish.

### Standalone unification

- Consolidated the former `font-rename-neo` engine and `font-rename-neo-gui` Windows interface into a single standalone project: **Aoni Font Renamer** (`aoni-font-renamer` / `aoni_font_renamer`), with a single version number and unified packaging, tests, documentation and CI.
- Core CLI installation (`pip install .`) stays Qt-free; the portable Windows package excludes unused Qt Addons, PDF, WebEngine, QML, Quick, Multimedia and 3D modules via PyInstaller while keeping `PySide6` as the install dependency so Qt's Windows DLL loader initializes cleanly.
- Moved `--no-recursive` and structured `--gui-events` (`progress`, `op`, `status`, `summary`) directly into the engine so `GUI_EVENT:` lines never enter `--log` files, removing all runtime monkey-patching from the worker and eliminating hidden legacy widgets from `app.py`.
- Modularized the engine into focused submodules: `timestamps.py`, `logging_utils.py`, `names.py`, `normalize.py` and `manifest.py` (with re-exports in `rename.py`).
- Added `--manifest PATH` and SHA-256 verified `--undo PATH` rollback (LIFO, no-overwrite, timestamp restoration and empty `BAK`/`DESCARTADOS` cleanup), wired to a **Deshacer último / Undo last** button in the GUI.
- Added filtered **CSV / JSON export** (`Exportar… / Export…`) in the Results view.
- Cached SHA-256 digests across deduplication, provenance and destination checks; allowed `\r`/`\n` in Copyright (`nameID 0`) during `recover_mac_directory`; bounded long collision filenames in `discard_nonfont`.
- Updated executables (`AoniFontRenamer.exe`, `worker/AoniFontRenamerWorker.exe`), settings identity (`AoniFontRenamer`), default logs (`aoni_font_renamer[YYYY-MM-DD].log`) and `--version` output.

### Features

- Add an **Acerca de / About** dialog to the Windows GUI with the package version, author, ideaworks website, MIT license, Qt LGPL notice, third-party notices and license texts.
- Add WOFF and WOFF2 renaming, exact-byte deduplication and optional internal-name cleanup, preserving web format, metadata, private data, backups and original timestamps. Add `brotli` for WOFF2. Equivalent desktop and web files are kept; deduplication remains byte-for-byte only.
- Replace the legacy "F" icon with a new bold typographic "A" monogram for Aoni Font Renamer.
- Add switchable **Actividad / Resultados** tabs so console output remains accessible after a run completes.
- Emit real determinate progress (`N/M` and current filename) from the worker during preview, apply and internal-name normalization.
- Add folder drag-and-drop onto the main window, balanced 2×3 option checkbox layout, a **Status** filter dropdown, an empty-run message when a folder is already clean, and a right-click context menu on results (open folder, copy path, open `BAK`, open `DESCARTADOS`).
- Add optional `--quarantine-invalid` / **Move non-font files / Mover archivos no válidos** to preview moving zero-byte files and unrecognized font signatures to sibling `DESCARTADOS` folders, preserving dates and avoiding overwrites while keeping recognizable damaged fonts.
- Reconstruct identifiable damaged English Mac Roman name directories from matching Windows English fields when surviving records agree; recode text and preserve intact records.
- Recover zero-only English Macintosh name records from coherent Windows English records of the same field, validating target encoding and PostScript restrictions.
- Separate internal display-name cleanup from filename rules: preserve valid internal punctuation and replace forbidden filename characters with hyphens rather than deleting them.
- Preserve and warn about internal names containing null characters instead of stripping them into plausible but corrupted text.
- Skip internal edits when damaged name-table bounds could cause metadata loss.
- Style combo-box drop-downs and arrows explicitly in the Windows GUI.

### Fixes and cleanup

- Fix `discard_nonfont` on Windows to use `source.rename(target)` instead of `os.link()`, avoiding `PermissionError` and supporting FAT32/exFAT and network shares while still refusing overwrites and preserving timestamps.
- Read only the 4-byte header before deciding whether a file is a candidate for `DESCARTADOS`, avoiding reading valid fonts twice.
- Fall back to the cleaned original name when `anyascii` returns an empty or placeholder-only result for a non-Latin name.
- Translate `DISCARD:` and `REASON:` in the Spanish GUI detail view; update the Spanish log hint to match the centralized `logs/` folder; fix missing commas in the confirmation dialog (ES/EN); clarify excluded folder errors for `DESCARTADOS`.
- Remove unused legacy `--log-per-folder` code from the worker.
- Fix mojibake in `smoke_windows.py` and changelog history.
- Keep `check_dependencies.py` informational in CI (`continue-on-error: true`) so temporary PyPI outages do not block tests or builds.

## Prior history (as Font Rename Neo)

- **0.4.0 (2026-10-07)**: Separated package, module, commands, settings and logs as Font Rename Neo. Added `--version` and bundled Qt Spanish translations, centralized logs beside the executable, integrated preview table and confirmed worker events.
- **0.3.2 (2026-10-07)**: Preferred name records decoded with their declared encoding over guessed names or names containing null characters, preventing corrupted legacy Korean records from overriding valid localized names.
- **0.3.1**: Preserved filesystem modification/access timestamps and Windows creation timestamps across edits, backups and extracted collection members.
- **0.3.0**: Added cooperative cancellation checkpoints, bounded provenance caching (64 entries / 16 MiB), style recovery with `Unknown` placeholder, format-0 zero-padding compaction, ambiguous Mac Roman preservation, timestamped session logs and `BAK` subfolders.
- **0.2.10**: Fixed Linux filename-length failures for long non-Latin names by enforcing UTF-8 byte limits alongside Windows UTF-16 limits.
- **0.2.9**: First public fork release covering preview-first workflow, Windows filename rules, exact binary deduplication, metadata collision suffixes, transliteration, CFF/name manicule cleanup and Python 3.12–3.14 CI.

## Upstream heritage

Derived from the MIT-licensed `font-rename-fm` (Jay Soren / Futuremotion) and `whtsky/font-rename`. Original authorship and license notice are preserved in `LICENSE`.
