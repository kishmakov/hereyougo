import hashlib
import heapq
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from time import monotonic

import http_api


VERSION = "0.0.3"

BOT_KEY = os.environ["BOT_KEY"]
SERVER_REGISTRY_PATH = os.environ["SERVER_REGISTRY_PATH"]
SERVER_SECRET = os.environ["SERVER_SECRET"]
TELEGRAM_DELIVERY_RATE = float(os.environ["TELEGRAM_DELIVERY_RATE"])

USER_ID_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_-]{2,63}"
USER_ID_RE = re.compile(USER_ID_PATTERN)

MSG_ID_DESCRIPTION = (
    "Use 3-64 letters (case-sensitive), numbers, "
    f"underscores, or hyphens (regex: {USER_ID_PATTERN}). Remember it: server will only keep a hash of it."
)
MSG_HELP = "Choose/update your unique ID with /register <id>.\n\n" + MSG_ID_DESCRIPTION
MSG_PRIVATE_CHAT_ONLY = "Registration is only available in a private chat."
MSG_INVALID_ID = (
    "Invalid ID. Use 3-64 characters: letters, numbers, underscores, "
    "or hyphens; the first character must be a letter or number."
)
MSG_REGISTERED = "Registered."
MSG_ID_TAKEN = "That ID is already taken. Please choose another one."


class TelegramError(Exception):
    def __init__(self, description, error_code=None, retry_after=None):
        super().__init__(description)
        self.error_code = error_code
        self.retry_after = retry_after


def database():
    connection = sqlite3.connect(SERVER_REGISTRY_PATH, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def initialize_database():
    Path(SERVER_REGISTRY_PATH).parent.mkdir(parents=True, exist_ok=True)
    with database() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS registrations (
                telegram_user_id INTEGER PRIMARY KEY,
                telegram_chat_id INTEGER NOT NULL,
                user_id_hash BLOB NOT NULL UNIQUE,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )


def user_id_hash(user_id):
    return hashlib.sha256((SERVER_SECRET + user_id).encode("utf-8")).digest()


def register_user(telegram_user_id, telegram_chat_id, user_id):
    """Register or rename a user. Return False when the ID belongs to another user."""
    now = time.time()
    try:
        with database() as connection:
            connection.execute(
                """
                INSERT INTO registrations (
                    telegram_user_id, telegram_chat_id, user_id_hash,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(telegram_user_id) DO UPDATE SET
                    telegram_chat_id = excluded.telegram_chat_id,
                    user_id_hash = excluded.user_id_hash,
                    updated_at = excluded.updated_at
                """,
                (
                    telegram_user_id,
                    telegram_chat_id,
                    user_id_hash(user_id),
                    now,
                    now,
                ),
            )
    except sqlite3.IntegrityError:
        return False
    return True


def resolve_chat_id(user_id):
    with database() as connection:
        row = connection.execute(
            "SELECT telegram_chat_id FROM registrations WHERE user_id_hash = ?",
            (user_id_hash(user_id),),
        ).fetchone()
    return None if row is None else row["telegram_chat_id"]


@dataclass
class Notification:
    id: int
    chat_id: int
    message: str
    attempts: int = 0


class NotificationQueue:
    def __init__(self):
        self._condition = threading.Condition()
        self._ids = count(1)
        self._ready = []  # Ordered by notification ID.
        self._delayed = []  # Ordered by retry time, then notification ID.
        self._sending = 0
        self._failed = 0

    def enqueue(self, chat_id, message):
        with self._condition:
            notification = Notification(next(self._ids), chat_id, message)
            heapq.heappush(self._ready, (notification.id, notification))
            self._condition.notify()
            return notification.id

    def claim(self, *, block=True):
        with self._condition:
            while True:
                now = monotonic()
                while self._delayed and self._delayed[0][0] <= now:
                    _, notification_id, notification = heapq.heappop(self._delayed)
                    heapq.heappush(self._ready, (notification_id, notification))
                if self._ready:
                    self._sending += 1
                    return heapq.heappop(self._ready)[1]
                if not block:
                    return None
                timeout = self._delayed[0][0] - now if self._delayed else None
                self._condition.wait(timeout)

    def retry(self, notification, delay):
        with self._condition:
            self._sending -= 1
            heapq.heappush(
                self._delayed, (monotonic() + delay, notification.id, notification)
            )
            self._condition.notify()

    def finish(self, *, failed=False):
        with self._condition:
            self._sending -= 1
            self._failed += int(failed)

    def counts(self):
        with self._condition:
            return {
                "pending": len(self._ready) + len(self._delayed),
                "sending": self._sending,
                "failed": self._failed,
            }


NOTIFICATIONS = NotificationQueue()


def enqueue_notification(chat_id, message):
    return NOTIFICATIONS.enqueue(chat_id, message)


def queue_counts():
    return NOTIFICATIONS.counts()


def telegram_api(method, parameters, timeout=10):
    url = f"https://api.telegram.org/bot{BOT_KEY}/{method}"
    data = urllib.parse.urlencode(parameters).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise TelegramError(str(exc.reason), exc.code) from exc
        response_parameters = payload.get("parameters") or {}
        raise TelegramError(
            payload.get("description", str(exc.reason)),
            payload.get("error_code", exc.code),
            response_parameters.get("retry_after"),
        ) from exc

    if not payload.get("ok"):
        response_parameters = payload.get("parameters") or {}
        raise TelegramError(
            payload.get("description", "Telegram API request failed"),
            payload.get("error_code"),
            response_parameters.get("retry_after"),
        )
    return payload.get("result")


def send_telegram_message(chat_id, text):
    telegram_api("sendMessage", {"chat_id": chat_id, "text": text})


class DeliveryLimiter:
    def __init__(self, rate):
        self.minimum_interval = 1.0 / rate
        self.next_delivery = 0.0
        self.next_chat_delivery = {}
        self.lock = threading.Lock()

    def wait(self, chat_id):
        with self.lock:
            now = time.monotonic()
            send_at = max(
                now,
                self.next_delivery,
                self.next_chat_delivery.get(chat_id, 0.0),
            )
            self.next_delivery = send_at + self.minimum_interval
            self.next_chat_delivery[chat_id] = send_at + 1.0
            if len(self.next_chat_delivery) > 10_000:
                cutoff = now - 1.0
                self.next_chat_delivery = {
                    key: value
                    for key, value in self.next_chat_delivery.items()
                    if value >= cutoff
                }
        delay = send_at - now
        if delay:
            time.sleep(delay)

    def pause(self, delay):
        with self.lock:
            self.next_delivery = max(
                self.next_delivery,
                time.monotonic() + delay,
            )


DELIVERY_LIMITER = DeliveryLimiter(TELEGRAM_DELIVERY_RATE)


def delivery_loop():
    while True:
        notification = NOTIFICATIONS.claim()
        DELIVERY_LIMITER.wait(notification.chat_id)
        notification.attempts += 1
        delay = min(300, 2 ** min(notification.attempts, 8))
        try:
            send_telegram_message(notification.chat_id, notification.message)
        except TelegramError as exc:
            if exc.error_code in (400, 403, 404):
                NOTIFICATIONS.finish(failed=True)
            else:
                if exc.retry_after:
                    delay = exc.retry_after
                    DELIVERY_LIMITER.pause(delay)
                NOTIFICATIONS.retry(notification, delay)
            print(f"Telegram delivery failed: {exc}", flush=True)
        except (urllib.error.URLError, TimeoutError) as exc:
            NOTIFICATIONS.retry(notification, delay)
            print(f"Telegram delivery failed: {exc}", flush=True)
        except Exception as exc:
            NOTIFICATIONS.retry(notification, delay)
            print(f"Unexpected delivery failure: {exc}", flush=True)
        else:
            NOTIFICATIONS.finish()
        del notification


def registration_reply(update):
    message = update.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("text"), str):
        return

    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    chat_id = chat.get("id")
    telegram_user_id = sender.get("id")
    if chat_id is None or telegram_user_id is None:
        return

    if chat.get("type") != "private":
        enqueue_notification(chat_id, MSG_PRIVATE_CHAT_ONLY)
        return

    text = message["text"].strip()
    command, separator, argument = text.partition(" ")
    command = command.split("@", 1)[0].lower()
    user_id = argument.strip() if separator else ""

    if command == "/register":
        if not USER_ID_RE.fullmatch(user_id):
            reply = MSG_INVALID_ID
        elif register_user(telegram_user_id, chat_id, user_id):
            reply = MSG_REGISTERED.format(user_id=user_id)
        else:
            reply = MSG_ID_TAKEN
    else: # "/start", "/help"
        reply = MSG_HELP

    enqueue_notification(chat_id, reply)


def bot_polling_loop():
    offset = None
    while True:
        parameters = {
            "timeout": 30,
            "allowed_updates": json.dumps(["message"]),
        }
        if offset is not None:
            parameters["offset"] = offset
        try:
            updates = telegram_api("getUpdates", parameters, timeout=35)
            for update in updates:
                registration_reply(update)
                offset = update["update_id"] + 1
        except (TelegramError, urllib.error.URLError, TimeoutError) as exc:
            print(f"Telegram polling failed: {exc}", flush=True)
            time.sleep(2)
        except Exception as exc:
            print(f"Unexpected polling failure: {exc}", flush=True)
            time.sleep(2)


def main():
    if not BOT_KEY:
        raise RuntimeError("HEREYOUGO_BOT_KEY is not set")
    if not SERVER_SECRET:
        raise RuntimeError("SERVER_SECRET is not set")
    if TELEGRAM_DELIVERY_RATE <= 0 or TELEGRAM_DELIVERY_RATE > 30:
        raise RuntimeError("TELEGRAM_DELIVERY_RATE must be greater than 0 and at most 30")

    initialize_database()
    threading.Thread(target=delivery_loop, name="delivery", daemon=True).start()
    threading.Thread(target=bot_polling_loop, name="bot-polling", daemon=True).start()

    print(f"HereYouGo server {VERSION}", flush=True)
    print(f"Database: {SERVER_REGISTRY_PATH}", flush=True)
    http_api.serve(sys.modules[__name__])


if __name__ == "__main__":
    main()
