<p align="center">
  <img src="assets/aoni-font-renamer.svg" width="112" alt="Aoni Font Renamer icon">
</p>

<h1 align="center">Aoni Font Renamer</h1>

<p align="center">
  Bring order to a folder full of fonts: clear names from each file's own metadata,<br>
  exact duplicates removed, and a preview before anything changes.
</p>

<p align="center">
  <b>English</b> · <a href="README.es.md">Español</a> ·
  <a href="https://ideaworks.com.ar/software/aoni-font-renamer/">Product page</a>
</p>

> **Status: 0.5.0 Beta 1.** Ready to try. Keep a copy of your collection while you do, and read [Limits](#limits) first.

![Preview of the Windows app: current and proposed names before applying](docs/images/gui-preview-en.png)

## What it does

`descarga (3).ttf` becomes `Liberation Sans Bold Italic.ttf`, because the name is read from inside the font.

- **Preview first.** Nothing changes until you apply.
- Renames **TTF, OTF, WOFF, WOFF2** and extracts the members of **TTC / OTC** collections (the collection is kept).
- Removes only **byte-for-byte identical** copies, across all the folders you supply.
- Never overwrites: different fonts with the same name get a descriptive suffix.
- Transliterates non-Latin names as `Transliteration [Original]`.
- Optionally cleans up internal display names (the original is saved in `BAK`).
- Optionally moves empty or unrecognised files to `DESCARTADOS`.
- **Undo** verified with SHA-256.
- Works offline: no fonts, logs or usage data are sent anywhere.

## Install

### Windows app (no Python needed)

Download `AoniFontRenamer-<version>-windows-x64.zip` from [Releases](https://github.com/jabrugger/aoni-font-renamer/releases), extract **the whole folder** and run `AoniFontRenamer.exe`.

The executables are not code-signed, so Windows SmartScreen may warn you the first time.

### Command line (Python 3.12 or later)

Install the wheel from [Releases](https://github.com/jabrugger/aoni-font-renamer/releases), or from a clone:

```console
python -m pip install .
```

The wheel is meant for the command line. For the desktop app use the ZIP above, or run it from a clone:

```console
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[gui]"
.venv\Scripts\python launch_gui.py
```

## Using the app

1. **Choose folder** (or drag it onto the window). *Include subfolders* is on by default.
2. Pick the options and press **Preview**.
3. Check the **Results** tab: search, filter, open the detail of each change, or export to CSV / JSON.
4. Press **Apply changes** and confirm.
5. If something is not what you expected, press **Undo last** before closing the app.

The interface is available in English and Spanish. Logs are written to `logs/` beside the executable.

## Using the command line

```console
aoni-font-renamer "C:\Fonts"                                   # preview
aoni-font-renamer "C:\Fonts" --apply --manifest run.json       # apply, keeping an undo record
aoni-font-renamer --undo run.json                              # preview the undo
aoni-font-renamer --undo run.json --apply                      # undo
```

`python -m aoni_font_renamer` works too.

| Option | Effect |
| --- | --- |
| `--apply` | Apply the changes. Without it, only a preview. |
| `--dry-run` | Explicit preview; cannot be combined with `--apply`. |
| `--manifest PATH` | Record what was applied, so it can be undone. **Without it there is no undo.** |
| `--undo PATH` | Revert a recorded run (preview unless `--apply`). |
| `--keep-duplicates` | Keep identical copies, with distinct names. |
| `--no-recursive` | Do not enter subfolders. |
| `--no-transliterate` | Use only the original internal name. |
| `--normalize-internal` | Clean internal display names; originals go to `BAK`. |
| `--quarantine-invalid` | Move empty or unrecognised files to `DESCARTADOS`. |
| `--log [PATH]` | Also write a UTF-8 log. |

## Limits

- **Deleting duplicates is permanent** (they do not go to the Recycle Bin). They can be restored only with the undo record, while the kept copy is unchanged.
- The undo record is written **when the run ends**. If the process is killed, crashes or the computer loses power in the middle, the changes already made have no undo.
- In the app, **Undo last** covers only the latest run and is no longer offered after closing it. The record stays in `logs/manifests/` and can be used with `worker\AoniFontRenamerWorker.exe --undo <file> --apply`.
- Anything inside a folder named `BAK` or `DESCARTADOS`, or starting with a dot, is skipped. This also applies when a **parent** of the chosen folder has such a name.
- Symlinks are skipped. Duplicates are only detected when the files are identical byte for byte.
- It does not install, activate, convert or draw fonts. Use it on your own collection folders, not on the system font folder.
- The packaged app is Windows x64 only. The command line is tested on Windows and Linux; macOS is untested.

## How names are chosen

- Valid native-language internal names are preferred; English Windows records take priority over legacy Macintosh ones.
- Characters that Windows does not allow become `-`; reserved device names are protected; a leading `☞` is removed.
- Same name, different content: up to two descriptive fields (style, version, maker, weight, width…), then a short SHA-256 prefix, then a number.
- Names are capped at 180 UTF-16 units and 235 UTF-8 bytes before the extension.
- Damaged but recognisable fonts are kept untouched for you to review.
- Original modification and creation dates are preserved.

With `--normalize-internal`, display family, style and full-name records are cleaned (padding, control characters, `☞`), invalid `DSIG` signatures are removed after edits, the result is re-read before replacing the file, and edits are skipped when a damaged table could lose metadata.

## Development

```console
python -m pip install -e ".[build]"
python -m unittest discover -v          # set QT_QPA_PLATFORM=offscreen for headless runs
python tools/build_windows.py
python tools/smoke_windows.py
```

The tests build their own throwaway fonts; no font files are stored in the repository. See [CONTRIBUTING](CONTRIBUTING.md), [SECURITY](SECURITY.md), [CHANGELOG](CHANGELOG.md) and [VERSIONING](VERSIONING.md).

## License

[MIT](LICENSE). The engine derives from MIT-licensed work by Jay Soren / Futuremotion (`font-rename-fm`) and Wu Haotian ([`whtsky/font-rename`](https://github.com/whtsky/font-rename)). The Windows package includes Qt / PySide6 under the LGPL and other components listed in [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES.md).

Made by Jorge Andrés Brugger · [ideaworks](https://ideaworks.com.ar/)
