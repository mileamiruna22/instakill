import sqlite3

import pytest

from app.config import load_settings
from app.db import database


def test_settings_are_loaded_from_environment(monkeypatch):
    monkeypatch.setenv("LLM_URL", "http://localhost:1234/v1/chat/completions")
    monkeypatch.setenv("LLM_MODEL", "local-model")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("SPAM_FILTER", "llm")

    settings = load_settings()

    assert settings.llm_url.endswith("/chat/completions")
    assert settings.llm_model == "local-model"
    assert settings.llm_timeout_seconds == 12.5
    assert settings.spam_filter == "llm"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LLM_TIMEOUT_SECONDS", "0"),
        ("LLM_TIMEOUT_SECONDS", "nan"),
        ("LLM_TIMEOUT_SECONDS", "not-a-number"),
        ("LLM_URL", "not-a-url"),
        ("LLM_MODEL", " "),
        ("SPAM_FILTER", "automatic"),
    ],
)
def test_invalid_settings_fail_explicitly(monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError):
        load_settings()


def test_init_db_migrates_existing_posts_to_unchecked(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy.db"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE user (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE post (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES user(id),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            INSERT INTO user (username) VALUES ('alice');
            INSERT INTO post (user_id, content) VALUES (1, 'old post');
            """
        )

    database.init_db()

    with sqlite3.connect(db_path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(post)")}
        status = conn.execute(
            "SELECT spam_status FROM post WHERE id = 1"
        ).fetchone()[0]
    assert "spam_status" in columns
    assert status == "unchecked"
