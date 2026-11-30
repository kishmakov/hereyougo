import json
import logging
import os
import sqlite3
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import ceil, isfinite
from threading import Lock
from time import monotonic
from typing import override


SERVER_PORT = int(os.environ["SERVER_PORT"])
MAX_BODY_SIZE = 64 * 1024
MAX_LOGGED_BODY = 256  # Bytes of a rejected request body kept in the log.
MAX_MESSAGE_LENGTH = int(os.environ["TELEGRAM_MAX_MESSAGE_LENGTH"])

log = logging.getLogger(__name__)


class NotificationHTTPServer(ThreadingHTTPServer):
    def __init__(self, address, backend, intake_rate):
        interval = 1.0 / intake_rate if intake_rate > 0 else 0.0
        if not isfinite(interval) or interval <= 0:
            raise ValueError("SERVER_INTAKE_RATE must be a positive finite rate")
        self.backend = backend
        self._intake_interval = interval
        self._intake_deadlines = OrderedDict()
        self._intake_lock = Lock()
        super().__init__(address, Handler)

    @override
    def handle_error(self, request, client_address):
        # Default prints the traceback to stderr, bypassing logging.
        log.exception("Unhandled error while serving %s", client_address[0])

    def enqueue(self, notification_id, chat_id, text):
        """Apply the same intake limit to every ID and queue only for registered chats."""
        key = self.backend.notification_id_hash(notification_id)
        with self._intake_lock:
            now = monotonic()
            while self._intake_deadlines:
                oldest_key = next(iter(self._intake_deadlines))
                if self._intake_deadlines[oldest_key] > now:
                    break
                self._intake_deadlines.popitem(last=False)

            deadline = self._intake_deadlines.get(key)
            if deadline is not None:
                return ceil(deadline - now)

            if chat_id is not None:
                self.backend.enqueue_notification(chat_id, text)
            self._intake_deadlines[key] = monotonic() + self._intake_interval
            return None


class Handler(BaseHTTPRequestHandler):
    """HTTP API. self.server.backend provides the registry and queue functions.

    The client library sends only well-formed requests, so every rejection is
    logged as a warning: they are a sign of probing or abuse.
    """

    _raw_body = b""

    @override
    def version_string(self):
        return f"HereYouGo/{self.server.backend.VERSION}"

    def do_GET(self):
        if self.path == "/health":
            # Public queue counts would expose which submissions reached the queue.
            self._respond(200, {"status": "ok"})
            return
        self._respond(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/telegram":
            self._respond(404, {"error": "not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._respond(400, {"error": "invalid content length"})
            return
        if length < 0:
            self._respond(400, {"error": "invalid content length"})
            return
        if length > MAX_BODY_SIZE:
            self._respond(413, {"error": "request too large"})
            return
        if "application/json" not in self.headers.get("Content-Type", ""):
            self._respond(415, {"error": "content type must be application/json"})
            return

        backend = self.server.backend
        self._raw_body = self.rfile.read(length)
        notification_id, text = self._notification(self._raw_body)
        if not notification_id or not backend.NOTIFICATION_ID_RE.fullmatch(notification_id):
            self._respond(400, {"error": "invalid or missing notification_id"})
            return
        if not text:
            self._respond(400, {"error": "empty notification"})
            return
        if len(text) > MAX_MESSAGE_LENGTH:
            log.info(f"Message for notification ID {notification_id} was truncated from {len(text)} to {MAX_MESSAGE_LENGTH} characters")
            text = text[:MAX_MESSAGE_LENGTH]

        try:
            chat_id = backend.resolve_chat_id(notification_id)
        except sqlite3.Error:
            log.exception("Registry lookup failed")
            self._respond(503, {"error": "registry unavailable"})
            return
        if chat_id is None:
            log.info(f"Notification ID {notification_id} was not found")

        retry_after = self.server.enqueue(notification_id, chat_id, text)
        if retry_after is not None:
            self._respond(429, {"error": "rate limit exceeded"}, retry_after=retry_after)
            return
        self._respond(202, {"status": "queued"})

    @override
    def log_request(self, code="-", size="-"):
        # Rejections are logged with their reason by _respond and log_error instead.
        if code < 400:
            super().log_request(code, size)

    @override
    def log_message(self, fmt, *args):
        log.info("%s - %s", self.address_string(), fmt % args)

    @override
    def log_error(self, fmt, *args):
        # Malformed HTTP, unsupported methods and timeouts, before any do_* handler runs.
        log.warning(
            "Rejected request from %s: %s, request line %r",
            self.address_string(),
            fmt % args,
            getattr(self, "requestline", ""),
        )

    def _notification(self, raw_body):
        if not raw_body:
            return "", ""
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return "", ""
        if not isinstance(payload, dict):
            return "", ""
        notification_id = str(payload.get("notification_id") or "").strip()
        text = str(payload.get("text") or "").strip()
        return notification_id, text

    def _respond(self, status, payload, *, retry_after=None):
        if status >= 400:
            log.warning(
                "Rejected request from %s: %d %s, request line %r, User-Agent %r, body %r",
                self.address_string(),
                status,
                payload.get("error"),
                self.requestline,
                self.headers.get("User-Agent"),
                self._raw_body[:MAX_LOGGED_BODY],
            )
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if retry_after is not None:
            self.send_header("Retry-After", str(retry_after))
        self.end_headers()
        self.wfile.write(body)


def serve(backend):
    """Listen for HTTP requests forever.

    backend must provide VERSION, NOTIFICATION_ID_RE, resolve_chat_id, notification_id_hash,
    and enqueue_notification.
    """
    intake_rate = float(os.environ["SERVER_INTAKE_RATE"])
    server = NotificationHTTPServer(("0.0.0.0", SERVER_PORT), backend, intake_rate)
    log.info("Listening on :%s", SERVER_PORT)
    server.serve_forever()
