"""Process-wide logging: every message and every crash goes to stderr and, if set, the log file."""

import faulthandler
import logging
import logging.handlers
import os
import sys
import threading

FORMAT = "%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s"
MAX_LOG_BYTES = 10 * 1024 * 1024
LOG_BACKUPS = 5

_fault_file = None  # Kept open for faulthandler, which writes to it on fatal signals.


def setup():
    """Configure the root logger and route uncaught exceptions and fatal errors to it.

    Logs go to stderr and, if $SERVER_LOG_PATH is set, to that file.
    """
    global _fault_file
    path = os.environ.get("SERVER_LOG_PATH")

    handlers = [logging.StreamHandler(sys.stderr)]  # Keeps `docker logs` useful.
    if path:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        handlers.append(
            logging.handlers.RotatingFileHandler(
                path, maxBytes=MAX_LOG_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8"
            )
        )
    logging.basicConfig(level=logging.INFO, format=FORMAT, handlers=handlers, force=True)
    logging.captureWarnings(True)

    sys.excepthook = _log_uncaught
    threading.excepthook = _log_uncaught_in_thread

    # Segfaults, aborts and the like cannot be logged from Python; faulthandler
    # writes their tracebacks straight to the file. After a rotation this file
    # handle points to the rotated copy, which is fine for such rare events.
    if path:
        _fault_file = open(path, "a", encoding="utf-8")
    faulthandler.enable(file=_fault_file or sys.stderr, all_threads=True)


def _log_uncaught(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    logging.getLogger("crash").critical(
        "Uncaught exception, exiting", exc_info=(exc_type, exc_value, exc_traceback)
    )


def _log_uncaught_in_thread(args):
    if args.exc_type is SystemExit:
        return
    name = args.thread.name if args.thread else "unknown"
    logging.getLogger("crash").critical(
        "Uncaught exception in thread %s; the thread has stopped",
        name,
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )
