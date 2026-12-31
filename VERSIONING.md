# Versioning policy

Aoni Font Renamer uses a single version number for the CLI engine and the desktop GUI, following `MAJOR.MINOR.PATCH` (`X.Y.Z`):

- **PATCH (`0.x.y`)**: typo corrections, bug fixes and maintenance without new features.
- **MINOR (`0.x.0`)**: new features or non-breaking enhancements; reset PATCH to zero.
- **MAJOR (`x.0.0`)**: major changes or the transition from development to a final release; reset MINOR and PATCH to zero.

## Stages

| Stage | Meaning | Example | Shown as |
| --- | --- | --- | --- |
| Beta | Ready to be tried; known limits remain. | `0.5.0b1` | 0.5.0 Beta 1 |
| Release candidate | Nearly finished; only fixes are expected. | `1.0.0rc1` | 1.0.0 RC 1 |
| Final | Usable by anyone. | `1.0.0` | 1.0.0 |

Git tags use the package version with a `v` prefix (`v0.5.0b1`). Beta and RC releases are marked as pre-releases.

Version numbers are kept synchronized in `pyproject.toml` and `aoni_font_renamer/__init__.py`. Each release updates `CHANGELOG.md`, documentation and download artifacts together. A leading zero denotes the current development stage, not a promise of API stability.
