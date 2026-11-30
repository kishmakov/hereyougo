import json
import os
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


SERVER_PORT = int(os.environ["SERVER_PORT"])
MAX_BODY_SIZE = 64 * 1024
MAX_MESSAGE_LENGTH = int(os.environ["TELEGRAM_MAX_MESSAGE_LENGTH"])


class Handler(BaseHTTPRequestHandler):
    """HTTP API. self.server.backend provides the registry and queue functions."""

    def version_string(self):
        return f"HereYouGo/{self.server.backend.VERSION}"

    def do_GET(self):
        if self.path == "/health":
            notifications = self.server.backend.queue_counts()
            self._respond(200, {"status": "ok", "notifications": notifications})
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

        backend = self.server.backend
        raw_body = self.rfile.read(length)
        user_id, text = self._notification(raw_body)
        if not user_id or not backend.USER_ID_RE.fullmatch(user_id):
            self._respond(400, {"error": "invalid or missing user_id"})
            return
        if not text:
            self._respond(400, {"error": "empty notification"})
            return
        if len(text) > MAX_MESSAGE_LENGTH:
            self._respond(400, {"error": f"notification exceeds {MAX_MESSAGE_LENGTH} characters"})
            return

        try:
            chat_id = backend.resolve_chat_id(user_id)
        except sqlite3.Error as exc:
            print(f"Registry lookup failed: {exc}", flush=True)
            self._respond(503, {"error": "registry unavailable"})
            return
        if chat_id is None:
            self._respond(404, {"error": "unknown user_id"})
            return

        try:
            notification_id = backend.enqueue_notification(chat_id, text)
        except sqlite3.Error as exc:
            print(f"Queue write failed: {exc}", flush=True)
            self._respond(503, {"error": "queue unavailable"})
            return
        self._respond(
            202,
            {"status": "queued", "notification_id": notification_id},
        )

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - {fmt % args}", flush=True)

    def _notification(self, raw_body):
        if not raw_body:
            return "", ""

        content_type = self.headers.get("Content-Type", "")
        if "application/json" in content_type:
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return "", ""
            if not isinstance(payload, dict):
                return "", ""
            user_id = str(payload.get("user_id") or "").strip()
            text = str(payload.get("text") or payload.get("message") or "").strip()
            return user_id, text

        user_id = self.headers.get("X-HereYouGo-User-ID", "").strip()
        text = raw_body.decode("utf-8", errors="replace").strip()
        return user_id, text

    def _respond(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(backend):
    """Listen for HTTP requests forever.

    backend must provide VERSION, USER_ID_RE, resolve_chat_id, enqueue_notification
    and queue_counts.
    """
    server = ThreadingHTTPServer(("0.0.0.0", SERVER_PORT), Handler)
    server.backend = backend
    print(f"Listening on :{SERVER_PORT}", flush=True)
    server.serve_forever()
