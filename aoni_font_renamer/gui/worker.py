"""Console worker entry point for the Aoni Font Renamer desktop GUI."""
from aoni_font_renamer import rename as engine


def main(argv=None):
    return engine.main(argv)


if __name__ == '__main__':
    raise SystemExit(main())
