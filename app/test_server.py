import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from typing import override
from unittest.mock import Mock, patch

import http_api
import server


MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "db" / "migrations"


def create_database(path):
    with sqlite3.connect(path) as connection:
        for migration in sorted(MIGRATIONS_DIR.glob("*.sql")):
            connection.executescript(migration.read_text())
    connection.close()


class RegistryTests(unittest.TestCase):
    @override
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_patch = patch.object(
            server,
            "SERVER_REGISTRY_PATH",
            str(Path(self.temporary_directory.name, "registry.sqlite3")),
        )
        self.secret_patch = patch.object(server, "SERVER_SECRET", "test-secret")
        self.database_patch.start()
        self.secret_patch.start()
        self.addCleanup(self.database_patch.stop)
        self.addCleanup(self.secret_patch.stop)
        self.enterContext(patch.object(server, "NOTIFICATIONS", server.NotificationQueue()))
        create_database(server.SERVER_REGISTRY_PATH)

    def test_registration_is_bidirectional_and_unique(self):
        with self.assertLogs(server.log, level="INFO") as logs:
            self.assertTrue(server.register_user(200, "alice"))
        self.assertEqual(logs.records[0].getMessage(), "Registered Telegram chat 200")
        self.assertEqual(server.resolve_chat_id("alice"), 200)

        with server.database() as connection:
            stored_hash = connection.execute(
                "SELECT notification_id_hash FROM registrations WHERE telegram_chat_id = 200"
            ).fetchone()["notification_id_hash"]
        self.assertEqual(len(stored_hash), 32)
        self.assertNotIn(b"alice", stored_hash)

        with self.assertNoLogs(server.log, level="INFO"):
            self.assertFalse(server.register_user(201, "alice"))
        self.assertEqual(server.resolve_chat_id("alice"), 200)

        self.assertTrue(server.register_user(200, "alice-new"))
        self.assertIsNone(server.resolve_chat_id("alice"))
        self.assertEqual(server.resolve_chat_id("alice-new"), 200)

    def test_database_is_never_created_by_server(self):
        missing = Path(self.temporary_directory.name, "missing.sqlite3")
        with patch.object(server, "SERVER_REGISTRY_PATH", str(missing)):
            with self.assertRaises(sqlite3.OperationalError):
                server.resolve_chat_id("alice")
        self.assertFalse(missing.exists())

    def test_notifications_use_memory(self):
        with server.database() as connection:
            tables = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        self.assertEqual([row["name"] for row in tables], ["registrations"])

        with patch.object(server, "database", side_effect=AssertionError("database used")):
            notification_id = server.enqueue_notification(200, "Job finished")
            notification = server.NOTIFICATIONS.claim(block=False)
            self.assertEqual(notification.id, notification_id)
            self.assertEqual(notification.chat_id, 200)
            self.assertEqual(notification.message, "Job finished")
            self.assertIsNone(server.NOTIFICATIONS.claim(block=False))
            self.assertEqual(
                server.queue_counts(),
                {"pending": 0, "sending": 1, "failed": 0},
            )
            server.NOTIFICATIONS.finish()
            self.assertEqual(
                server.queue_counts(),
                {"pending": 0, "sending": 0, "failed": 0},
            )

    def test_retry_waits_until_due_without_blocking_other_messages(self):
        queue = server.NOTIFICATIONS
        with patch.object(server, "monotonic", return_value=10) as clock:
            queue.enqueue(200, "retry me")
            first = queue.claim(block=False)
            queue.retry(first, delay=2)
            self.assertIsNone(queue.claim(block=False))
            queue.enqueue(201, "send now")
            self.assertEqual(queue.claim(block=False).message, "send now")
            queue.finish()
            clock.return_value = 12
            self.assertIs(queue.claim(block=False), first)
            queue.finish(failed=True)
        self.assertEqual(
            server.queue_counts(),
            {"pending": 0, "sending": 0, "failed": 1},
        )

    def test_register_command_queues_confirmation(self):
        server.registration_reply(
            {
                "message": {
                    "text": "/register research-job",
                    "chat": {"id": 200, "type": "private"},
                }
            }
        )

        self.assertEqual(server.resolve_chat_id("research-job"), 200)
        self.assertIn("Registered", server.NOTIFICATIONS.claim(block=False).message)

    def test_status_command_works_without_registration(self):
        for command in ("/status", "/status@HereYouGoBot"):
            server.registration_reply(
                {"message": {"text": command, "chat": {"id": 200, "type": "private"}}}
            )
            reply = server.NOTIFICATIONS.claim(block=False)
            self.assertEqual(reply.chat_id, 200)
            self.assertEqual(reply.message, "HereYouGo is online.")
            server.NOTIFICATIONS.finish()

    def test_duplicate_id_queues_rejection(self):
        self.assertTrue(server.register_user(200, "research-job"))
        server.registration_reply(
            {
                "message": {
                    "text": "/register research-job",
                    "chat": {"id": 201, "type": "private"},
                }
            }
        )

        self.assertEqual(server.resolve_chat_id("research-job"), 200)
        self.assertIn("already taken", server.NOTIFICATIONS.claim(block=False).message)

    def test_unregister_command_removes_only_the_calling_chats_registration(self):
        self.assertTrue(server.register_user(200, "alice"))
        self.assertTrue(server.register_user(201, "bob"))
        update = {
            "message": {
                "text": "/unregister",
                "chat": {"id": 200, "type": "private"},
            }
        }

        with self.assertLogs(server.log, level="INFO") as logs:
            server.registration_reply(update)
        self.assertEqual(logs.records[0].getMessage(), "Unregistered Telegram chat 200")
        self.assertIsNone(server.resolve_chat_id("alice"))
        self.assertEqual(server.resolve_chat_id("bob"), 201)
        self.assertEqual(
            server.NOTIFICATIONS.claim(block=False).message, server.MSG_UNREGISTERED
        )

        with self.assertNoLogs(server.log, level="INFO"):
            server.registration_reply(update)
        self.assertEqual(
            server.NOTIFICATIONS.claim(block=False).message, server.MSG_NOT_REGISTERED
        )
        self.assertTrue(server.register_user(202, "alice"))

    def test_unregister_command_requires_a_private_chat(self):
        self.assertTrue(server.register_user(200, "alice"))
        server.registration_reply(
            {
                "message": {
                    "text": "/unregister",
                    "chat": {"id": 200, "type": "group"},
                }
            }
        )

        self.assertEqual(server.resolve_chat_id("alice"), 200)
        self.assertEqual(
            server.NOTIFICATIONS.claim(block=False).message, server.MSG_PRIVATE_CHAT_ONLY
        )

    def http_server(self):
        with patch.object(http_api.ThreadingHTTPServer, "__init__", return_value=None):
            http_server = http_api.NotificationHTTPServer(("localhost", 0), server, 1)
        self.enterContext(patch.object(http_api.Handler, "log_message"))
        return http_server

    def request(self, http_server, request_line, body=b""):
        request = Mock()
        request.makefile.return_value = BytesIO(
            f"{request_line} HTTP/1.1\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n\r\n".encode() + body
        )
        http_api.Handler(request, ("127.0.0.1", 12345), http_server)
        return b"".join(call.args[0] for call in request.sendall.call_args_list)

    def post(self, http_server, notification_id):
        body = json.dumps({"notification_id": notification_id, "text": "Job finished"}).encode()
        response = self.request(http_server, "POST /telegram", body)
        return int(response.split(b" ", 2)[1]), response

    def test_status_replaces_health(self):
        http_server = self.http_server()
        response = self.request(http_server, "GET /status")
        headers, body = response.split(b"\r\n\r\n")
        self.assertTrue(headers.startswith(b"HTTP/1.0 200 "))
        self.assertEqual(json.loads(body), {"status": "ok"})
        with self.assertLogs(http_api.log, level="WARNING"):
            old_response = self.request(http_server, "GET /health")
        self.assertTrue(old_response.startswith(b"HTTP/1.0 404 "))

    def test_unknown_id_is_silently_discarded(self):
        self.assertTrue(server.register_user(200, "alice"))
        http_server = self.http_server()
        with patch.object(http_api, "monotonic", return_value=100), patch("time.time", return_value=100):
            status_before = self.request(http_server, "GET /status")
            for expected_status in (202, 429):
                known = self.post(http_server, "alice")
                with self.assertLogs(http_api.log, level="INFO") as logs:
                    unknown = self.post(http_server, "missing-id")
                self.assertEqual(unknown, known)
                self.assertEqual(unknown[0], expected_status)
                messages = [record.getMessage() for record in logs.records]
                self.assertEqual(messages[0], "Notification ID missing-id was not found")
                if expected_status == 202:
                    self.assertEqual(len(messages), 1)
                else:
                    self.assertEqual(len(messages), 2)
                    self.assertTrue(messages[1].startswith("Rejected request from 127.0.0.1: 429 "))
            self.assertEqual(self.request(http_server, "GET /status"), status_before)
        self.assertEqual(server.NOTIFICATIONS.claim(block=False).chat_id, 200)
        self.assertIsNone(server.NOTIFICATIONS.claim(block=False))

    def test_http_rate_limit_is_per_id_and_concurrent(self):
        self.assertTrue(server.register_user(200, "alice"))
        self.assertTrue(server.register_user(201, "bob"))
        http_server = self.http_server()

        def post(notification_id):
            return self.post(http_server, notification_id)

        with patch.object(http_api, "monotonic", return_value=100) as clock:
            with ThreadPoolExecutor(max_workers=4) as executor:
                responses = list(executor.map(post, ["alice"] * 4))
            self.assertEqual(sorted(status for status, _ in responses), [202, 429, 429, 429])
            for status, response in responses:
                if status == 429:
                    self.assertIn(b"Retry-After: 1\r\n", response)
            self.assertEqual(post("bob")[0], 202)
            clock.return_value += 1
            self.assertEqual(post("alice")[0], 202)

        self.assertEqual(server.queue_counts()["pending"], 3)


class RequestParsingTests(unittest.TestCase):
    def handler(self, content_type):
        handler = object.__new__(http_api.Handler)
        handler.headers = {"Content-Type": content_type}
        return handler

    def test_json_notification(self):
        handler = self.handler("application/json")
        self.assertEqual(
            handler._notification(b'{"notification_id":"alice","text":"done"}'),
            ("alice", "done"),
        )


if __name__ == "__main__":
    unittest.main()
