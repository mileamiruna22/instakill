import csv
from datetime import datetime, timezone
import math
import sqlite3

import pytest

from app.db.database import SCHEMA
from app.services.feed_service import FeedService
from scripts import evaluate
from scripts.seed_movielens import seed_movielens

CUTOFF = datetime(2024, 1, 10, tzinfo=timezone.utc)


def _fixture_database(path):
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT INTO user (id, username, created_at) VALUES (?, ?, ?)",
            [
                (1, "alice", "2024-01-01 00:00:00"),
                (2, "bob", "2024-01-01 00:00:00"),
                (3, "carol", "2024-01-01 00:00:00"),
                (4, "catalog", "2024-01-01 00:00:00"),
                (5, "future_user", "2024-01-11 00:00:00"),
            ],
        )
        conn.executemany(
            "INSERT INTO post (id, user_id, content, created_at) VALUES (?, ?, ?, ?)",
            [
                (1, 4, "post 1", "2024-01-01 00:00:00"),
                (2, 4, "post 2", "2024-01-02 00:00:00"),
                (3, 4, "post 3", "2024-01-03 00:00:00"),
                (4, 4, "post 4", "2024-01-04 00:00:00"),
                (5, 4, "post 5", "2024-01-05 00:00:00"),
                (6, 4, "post 6", "2024-01-06 00:00:00"),
                (7, 4, "post 7", "2024-01-07 00:00:00"),
                (8, 4, "future post", "2024-01-11 00:00:00"),
                (9, 5, "future author's post", "2024-01-11 00:00:00"),
            ],
        )
        conn.executemany(
            'INSERT INTO "like" (user_id, post_id, created_at) VALUES (?, ?, ?)',
            [
                (1, 1, "2024-01-01 01:00:00"),
                (1, 2, "2024-01-02 01:00:00"),
                (1, 3, "2024-01-03 01:00:00"),
                (2, 1, "2024-01-01 02:00:00"),
                (2, 2, "2024-01-02 02:00:00"),
                (2, 3, "2024-01-03 02:00:00"),
                (3, 1, "2024-01-01 03:00:00"),
                (3, 2, "2024-01-02 03:00:00"),
                (1, 4, "2024-01-10 00:00:00"),
                (1, 8, "2024-01-12 00:00:00"),
                (2, 5, "2024-01-11 00:00:00"),
                (3, 4, "2024-01-12 00:00:00"),
                (5, 9, "2024-01-12 00:00:00"),
            ],
        )
        conn.executemany(
            "INSERT INTO follow (follower_id, followed_user_id, created_at) "
            "VALUES (?, ?, ?)",
            [
                (1, 4, "2024-01-01 01:00:00"),
                (2, 4, "2024-01-01 02:00:00"),
                (3, 4, "2024-01-01 03:00:00"),
                (1, 3, "2024-01-11 00:00:00"),
                (5, 4, "2024-01-12 00:00:00"),
            ],
        )
        conn.executemany(
            "INSERT INTO post_topic (post_id, topic) VALUES (?, ?)",
            [(post_id, "sample") for post_id in range(1, 9)],
        )


def test_ndcg_at_10_handles_no_relevant_all_first_and_third_position():
    assert evaluate.ndcg_at_10([1, 2], set()) == 0.0
    assert evaluate.ndcg_at_10([1, 2, 3], {1, 2, 3}) == 1.0
    assert evaluate.ndcg_at_10([1, 2, 3], {3}) == pytest.approx(
        1 / math.log2(4)
    )


def test_snapshot_excludes_all_post_cutoff_likes_posts_and_follows(tmp_path):
    source = tmp_path / "source.db"
    snapshot = tmp_path / "snapshot.db"
    _fixture_database(source)

    evaluate.build_snapshot(source, snapshot, CUTOFF)

    with sqlite3.connect(snapshot) as conn:
        assert conn.execute(
            'SELECT COUNT(*) FROM "like" WHERE julianday(created_at) >= julianday(?)',
            ("2024-01-10 00:00:00",),
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM post WHERE julianday(created_at) >= julianday(?)",
            ("2024-01-10 00:00:00",),
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM follow WHERE julianday(created_at) >= julianday(?)",
            ("2024-01-10 00:00:00",),
        ).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM follow").fetchone()[0] == 3
        assert conn.execute(
            "SELECT COUNT(*) FROM user WHERE id = 5"
        ).fetchone()[0] == 0

    with sqlite3.connect(source) as conn:
        assert conn.execute(
            """SELECT COUNT(*) FROM "like"
               WHERE created_at >= '2024-01-10 00:00:00'"""
        ).fetchone()[0] > 0
        assert conn.execute(
            "SELECT COUNT(*) FROM post WHERE created_at >= '2024-01-10 00:00:00'"
        ).fetchone()[0] == 2


def test_evaluation_csv_is_deterministic_for_the_same_database(tmp_path):
    db_path = tmp_path / "fixture.db"
    _fixture_database(db_path)

    first = tmp_path / "first"
    second = tmp_path / "second"
    evaluate.evaluate(db_path, CUTOFF, 42, first)
    evaluate.evaluate(db_path, CUTOFF, 42, second)

    assert (first / "eval_results.csv").read_bytes() == (
        second / "eval_results.csv"
    ).read_bytes()
    assert (first / "baseline_table.md").read_bytes() == (
        second / "baseline_table.md"
    ).read_bytes()
    dashboard = (first / "dashboard.html").read_text(encoding="utf-8")
    assert "Learned minus the best baseline" in dashboard
    assert "95% CI" in dashboard
    with (first / "eval_results.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert {row["user_id"] for row in rows} == {"1", "2"}
    assert len(rows) == 2 * len(evaluate.STRATEGIES)


def test_evaluation_calls_feed_service_for_all_api_strategies(tmp_path, monkeypatch):
    db_path = tmp_path / "fixture.db"
    _fixture_database(db_path)
    calls = []
    original = FeedService.get_feed

    def tracked(self, user_id, limit=20, strategy="for_you"):
        calls.append((user_id, strategy))
        return original(self, user_id, limit, strategy)

    monkeypatch.setattr(FeedService, "get_feed", tracked)
    evaluate.evaluate(db_path, CUTOFF, 42, tmp_path / "reports")

    assert len(calls) == 2 * len(evaluate.API_STRATEGIES)
    assert {strategy for _, strategy in calls} == set(evaluate.API_STRATEGIES)
    assert {user_id for user_id, _ in calls} == {1, 2}


def test_movielens_seeder_preserves_event_times_and_refuses_overwrite(tmp_path):
    data_dir = tmp_path / "ml-latest-small"
    data_dir.mkdir()
    (data_dir / "movies.csv").write_text(
        "movieId,title,genres\n1,First Movie,Drama|Romance\n2,Second Movie,Comedy\n",
        encoding="utf-8",
    )
    (data_dir / "ratings.csv").write_text(
        "userId,movieId,rating,timestamp\n"
        "1,1,5.0,1000000000\n"
        "1,2,2.0,1000000001\n"
        "2,1,4.0,1000000002\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "seed.db"

    assert seed_movielens(data_dir, db_path) == (3, 2, 2)

    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM post").fetchone()[0] == 2
        assert conn.execute('SELECT COUNT(*) FROM "like"').fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM post_topic").fetchone()[0] == 3
        assert conn.execute(
            "SELECT created_at FROM post WHERE content LIKE 'First Movie%'"
        ).fetchone()[0] == "2001-09-09 01:46:40"

    with pytest.raises(FileExistsError, match="already contains"):
        seed_movielens(data_dir, db_path)
