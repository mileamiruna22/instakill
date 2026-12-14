"""SQLite bootstrap for InstaKill. Uses the stdlib sqlite3 module (see R11)."""
import sqlite3
import os
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent.parent / "instakill.db"
db_override = os.getenv("INSTA_DB_PATH")
if db_override:
    DB_PATH = Path(db_override).resolve()

SCHEMA = """
CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS post (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES user(id),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    spam_status TEXT NOT NULL DEFAULT 'unchecked'
        CHECK (spam_status IN ('ok', 'spam', 'unchecked'))
);

CREATE TABLE IF NOT EXISTS follow (
    follower_id INTEGER NOT NULL REFERENCES user(id),
    followed_user_id INTEGER NOT NULL REFERENCES user(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (follower_id, followed_user_id),
    CHECK (follower_id != followed_user_id)
);

CREATE TABLE IF NOT EXISTS "like" (
    user_id INTEGER NOT NULL REFERENCES user(id),
    post_id INTEGER NOT NULL REFERENCES post(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, post_id)
);

CREATE TABLE IF NOT EXISTS post_topic (
    post_id INTEGER NOT NULL REFERENCES post(id),
    topic TEXT NOT NULL CHECK (length(trim(topic)) > 0),
    PRIMARY KEY (post_id, topic)
);

CREATE INDEX IF NOT EXISTS idx_follow_follower
    ON follow (follower_id, followed_user_id);
CREATE INDEX IF NOT EXISTS idx_like_post_created
    ON "like" (post_id, created_at);
CREATE INDEX IF NOT EXISTS idx_like_user_created
    ON "like" (user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_post_topic_topic
    ON post_topic (topic, post_id);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(SCHEMA)
        post_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(post)")
        }
        if "spam_status" not in post_columns:
            conn.execute(
                """
                ALTER TABLE post ADD COLUMN spam_status TEXT NOT NULL
                    DEFAULT 'unchecked'
                    CHECK (spam_status IN ('ok', 'spam', 'unchecked'))
                """
            )


if __name__ == "__main__":
    init_db()
    print(f"Initialized database at {DB_PATH}")
