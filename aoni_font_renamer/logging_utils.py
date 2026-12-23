"""Timestamped UTF-8 session logging and FontTools diagnostic capture."""
import contextlib
from datetime import datetime
import json
import logging
from pathlib import Path
import sys


def local_timestamp():
    return datetime.now().isoformat(sep=' ', timespec='milliseconds')


class TimestampedLog:
    """Prefix physical log lines, even when print writes text and newline separately."""
    def __init__(self, logfile):
        self.logfile = logfile
        self.line_start = True

    def write(self, text):
        for part in text.splitlines(keepends=True):
            if self.line_start:
                self.logfile.write(f'[{local_timestamp()}] ')
            self.logfile.write(part)
            self.line_start = part.endswith('\n')
        return len(text)

    def flush(self):
        self.logfile.flush()


class TeeOutput:
    def __init__(self, console, logfile):
        self.console = console
        self.logfile = logfile

    def write(self, text):
        self.logfile.write(text)
        self.logfile.flush()
        self.console.write(text)
        self.console.flush()
        return len(text)

    def flush(self):
        self.logfile.flush()
        self.console.flush()


@contextlib.contextmanager
def text_log(logfile, arguments):
    timestamp = local_timestamp
    timestamped_log = TimestampedLog(logfile)
    with contextlib.redirect_stdout(TeeOutput(sys.stdout, timestamped_log)), contextlib.redirect_stderr(TeeOutput(sys.stderr, timestamped_log)):
        print(f'\n=== START {timestamp()} ===')
        print('ARGUMENTS: ' + json.dumps(arguments, ensure_ascii=False))
        try:
            yield
        except BaseException as exc:
            print(f'=== END {timestamp()} | FAILED: {type(exc).__name__}: {exc} ===', file=sys.stderr)
            raise
        else:
            print(f'=== END {timestamp()} ===')


class FontDiagnosticHandler(logging.Handler):
    def __init__(self, path, on_event=None):
        super().__init__(logging.WARNING)
        self.path = path
        self.on_event = on_event

    def emit(self, record):
        detail = f'{record.levelname} (fontTools): {record.getMessage()}\n  FILE: {self.path}'
        print(detail, file=sys.stderr, flush=True)
        if self.on_event is not None:
            action = 'error' if record.levelno >= logging.ERROR else 'warning'
            p = Path(self.path)
            self.on_event({'type': 'op', 'action': action, 'folder': str(p.parent),
                           'current': p.name, 'new': p.name, 'detail': detail})


@contextlib.contextmanager
def font_diagnostics(path, on_event=None):
    """Attach the current font to library diagnostics without duplicate output."""
    logger = logging.getLogger('fontTools')
    previous = (logger.handlers[:], logger.level, logger.propagate)
    handler = FontDiagnosticHandler(path, on_event)
    logger.handlers = [handler]
    logger.setLevel(logging.WARNING)
    logger.propagate = False
    try:
        yield
    finally:
        logger.handlers, logger.level, logger.propagate = previous
        handler.close()
