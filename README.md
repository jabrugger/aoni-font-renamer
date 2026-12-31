# Aoni Font Renamer

A standalone, preview-first font renaming tool with a cross-platform Python CLI and an optional Windows desktop GUI. It renames fonts from their internal names, removes byte-identical duplicates, transliterates non-Latin names, optionally normalizes internal display names and can quarantine empty or unrecognized files.

Aoni Font Renamer unifies the former `font-rename-neo` engine and `font-rename-neo-gui` desktop interface into one independent repository and package (`aoni-font-renamer` / `aoni_font_renamer`). Its MIT-licensed engine heritage originates from `font-rename-fm` (Jay Soren / Futuremotion) and `whtsky/font-rename`; original authorship and license are preserved in [LICENSE](LICENSE).

## Install

Requires Python 3.12 or later.

**CLI only (no Qt required):**

```console
python -m pip install .
```

**With desktop GUI:**

```console
python -m pip install -e ".[gui]"
```

**Development and Windows packaging:**

```console
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[build]"
```

Verify the installed CLI with:

```console
python -m aoni_font_renamer --version
```

## CLI usage

Preview is the default. No files are modified until `--apply` is supplied:

```console
python -m aoni_font_renamer "C:\Fonts"
python -m aoni_font_renamer "C:\Fonts" "D:\MoreFonts"
python -m aoni_font_renamer "C:\Fonts" --apply
```

You can also invoke the installed entry point `aoni-font-renamer` directly.

### Options

| Option | Effect |
| --- | --- |
| `--apply` | Apply renames, collection extraction, duplicate removal, optional normalization and quarantine. |
| `--dry-run` | Explicit preview; incompatible with `--apply`. |
| `--keep-duplicates` | Keep exact copies too, with distinct filenames. |
| `--no-transliterate` | Use only the original internal name. |
| `--normalize-internal` | Also clean internal display names; `--apply` creates backups in a sibling `BAK` subfolder. |
| `--quarantine-invalid` | Move zero-byte files and files with unrecognized font signatures to sibling `DESCARTADOS` folders (preview unless `--apply`). |
| `--no-recursive` | Process only files directly inside the supplied folders without descending into subfolders. |
| `--manifest PATH` | Write a JSON manifest of applied operations for SHA-256 verified rollback with `--undo`. |
| `--undo PATH` | Revert operations recorded in a JSON manifest (preview unless `--apply`). |
| `--log [PATH]` | Append all output to a UTF-8 log and keep console output. Without `PATH`, uses `aoni_font_renamer[YYYY-MM-DD].log` in the current folder. |

### Logging

`--log` writes UTF-8 session logs with the running PC's local date/time and milliseconds on every line (including FontTools diagnostics), plus start/end markers, arguments and exit status. Existing contents are preserved; the parent folder must exist. If the log cannot be opened, processing stops before any font changes.

## Windows GUI

Launch from source with:

```console
.venv\Scripts\python launch_gui.py
```

Or build the portable Windows x64 package:

```console
.venv\Scripts\python tools/build_windows.py
.venv\Scripts\python tools/smoke_windows.py
```

The portable archive (`dist/AoniFontRenamer-<version>-windows-x64.zip`) bundles Python, Qt and the worker executable (`AoniFontRenamer/AoniFontRenamer.exe` and `worker/AoniFontRenamerWorker.exe`). Keep all extracted folders together. The application is not code-signed.

- **Single folder selection** with **Include subfolders / Incluir subcarpetas** enabled by default (`BAK` and `DESCARTADOS` are excluded).
- **Integrated preview and live results**: searchable, filterable table showing pending, processing, confirmed completion, unchanged, error and not-processed states. Internal edits report independently from file operations. Supports exporting the filtered view to **CSV / JSON**.
- **Safe Undo**: applied runs save a JSON manifest beside logs; **Deshacer último / Undo last** reverts renames, internal edits, discarded files, extractions and restorable duplicates with SHA-256 verification and confirmation defaulting to **No**.
- **Cooperative cancellation**: active Preview/Apply buttons turn into Stop and stop cleanly between font operations.
- **Apply without preview / Aplicar sin vista previa**: unchecked on every startup; confirmation always defaults to **No**.
- **Centralized logs**: stored in `logs/aoni_font_renamer[YYYY-MM-DD].log` beside the executable (or in `logs/` of the project directory when running from source). Configurable via **Logs…**. Screen buffer keeps the latest 3,000 lines; **Clear screen** never truncates log files.
- **Acerca de / About**: version, author, project license, third-party notices and license texts.
- **Spanish and English** UI, including Qt standard dialogs. No fonts, logs or telemetry are uploaded.

## Behavior

- Recursively processes **TTF, OTF, WOFF, WOFF2, TTC and OTC** files. WOFF/WOFF2 keep their web format (Brotli included) and preserve optional web metadata and private data during internal-name edits. Symlinks and hidden paths starting with `.` are skipped.
- Prefers valid native-language internal names; English Windows records take priority over legacy Macintosh records for Latin names. Detects some legacy records containing ASCII bytes mislabeled as Unicode.
- Replaces forbidden Windows filename characters with `-`, normalizes whitespace/trailing dots and spaces, protects reserved device names and removes leading `☞` markers when followed by a name.
- Transliterates non-Latin names as `Transliteration [Original]`, falling back to the original name if transliteration produces an empty/unusable result.
- Deduplicates across all supplied folders using SHA-256 to narrow candidates and exact byte-by-byte comparison to decide. Only byte-identical files are removed.
- Preserves distinct contents sharing a name using up to two descriptive fields (style, version, manufacturer, weight, width, PostScript name, unique ID), then a 12-digit SHA-256 prefix, and numbering as a final fallback.
- Limits filename stems to 180 UTF-16 units and 235 UTF-8 bytes before the extension, reserving space for backups on 255-byte filesystems.
- Extracts TTC/OTC members while retaining one original collection. A bad member does not block other members.
- Keeps unreadable or damaged recognizable fonts for review. With `--quarantine-invalid`, only zero-byte files and unrecognized signatures are moved to `DESCARTADOS` without overwriting existing files.
- Preserves original modification/access timestamps and Windows creation timestamps across internal edits, backups, extracted members and quarantined files.
- Uses a bounded provenance cache (64 entries / 16 MiB) for validated backups so repeat runs stay safe and stable.

## Optional internal-name normalization

With `--normalize-internal`:

- Compacts redundant zero padding in validated format-0 name tables.
- Cleans display family, style and full-name records (whitespace, control characters, leading `☞` markers) while preserving valid internal punctuation (`:`, `?`, `*`, `.`).
- Recovers unusable nonempty style fields from matching records or coherent OS/2/head metadata (falling back to `Unknown` when evidence conflicts or is missing).
- Recovers zero-only English Mac Roman display/PostScript records and identifiable damaged English Mac Roman record directories when matching Windows English records agree.
- Removes leading manicules from CFF `FamilyName` and `FullName`.
- Skips internal edits when damaged name-table bounds could cause metadata loss, and preserves ambiguous/null-containing records with warnings.
- Removes invalidated `DSIG` signatures after edits, verifies round-trip parsing before replacing files and stores original bytes in `BAK/<filename>.original.bak`.

## Tests

```console
python -m unittest discover -s tests -p "test_rename.py" -v
```

For GUI tests as well (with Qt installed):

```console
set QT_QPA_PLATFORM=offscreen
python -m unittest discover -v
```

All 132 tests (96 engine, 36 GUI) generate their own disposable fonts; no user font collection is included in the repository.

## License

MIT — see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Maintained by [jabrugger](https://github.com/jabrugger).
