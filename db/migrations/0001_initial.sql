-- Initial registry schema.
PRAGMA journal_mode = WAL;

CREATE TABLE registrations (
    telegram_user_id INTEGER PRIMARY KEY,
    telegram_chat_id INTEGER NOT NULL,
    notification_id_hash BLOB NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

PRAGMA user_version = 1;
