import sqlite3

from app.db import database
from scripts import seed_db


def test_seed_is_idempotent_and_creates_follows_likes_and_topics(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "seed.db"
    monkeypatch.setattr(database, "DB_PATH", database_path)

    seed_db.seed()
    seed_db.seed()

    conn = sqlite3.connect(database_path)
    try:
        counts = {
            table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            for table in ("user", "post", "follow", "like", "post_topic")
        }
        spam_statuses = {
            row[0]
            for row in conn.execute("SELECT DISTINCT spam_status FROM post")
        }
    finally:
        conn.close()

    assert counts == {
        "user": len(seed_db.USERS),
        "post": len(seed_db.POSTS),
        "follow": len(seed_db.FOLLOWS),
        "like": len(seed_db.LIKES),
        "post_topic": sum(len(topics) for _, _, topics in seed_db.POST_TOPICS),
    }
    assert spam_statuses == {"unchecked"}
