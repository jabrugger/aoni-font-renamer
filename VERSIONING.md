# Versioning policy

Aoni Font Renamer uses a single version number for the CLI engine and the desktop GUI, following `MAJOR.MINOR.PATCH` (`X.Y.Z`):

- **PATCH (`0.x.y`)**: typo corrections, bug fixes and maintenance without new features.
- **MINOR (`0.x.0`)**: new features or non-breaking enhancements; reset PATCH to zero.
- **MAJOR (`x.0.0`)**: major changes or the transition from development to a final release; reset MINOR and PATCH to zero.

Version numbers are kept synchronized in `pyproject.toml` and `aoni_font_renamer/__init__.py`. Each release updates `CHANGELOG.md`, documentation and download artifacts together. A leading zero denotes the current development stage, not a promise of API stability.
