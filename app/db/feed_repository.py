"""SQLite reads needed to construct a user's feed candidates and signals."""
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timezone
import sqlite3

from app.domain.feed import FeedContext
from app.domain.models import Post
from app.db.database import get_connection


def _database_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class SqliteFeedRepository:
    def __init__(self, connect: Callable[[], sqlite3.Connection] = get_connection) -> None:
        self._connect = connect

    def get_feed_context(self, user_id: int, now: datetime) -> FeedContext | None:
        now_text = _database_timestamp(now)
        with closing(self._connect()) as conn:
            if conn.execute("SELECT 1 FROM user WHERE id = ?", (user_id,)).fetchone() is None:
                return None

            rows = conn.execute(
                """
                SELECT p.id, p.user_id, p.content, p.created_at,
                    (SELECT COUNT(*)
                     FROM "like" AS popularity
                     WHERE popularity.post_id = p.id
                       AND popularity.created_at < ?) AS like_count
                FROM post AS p
                WHERE p.user_id != ?
                  AND p.created_at <= ?
                  AND (
                    NOT EXISTS (
                        SELECT 1 FROM follow AS any_follow
                        WHERE any_follow.follower_id = ?
                    )
                    OR EXISTS (
                        SELECT 1 FROM follow AS followed
                        WHERE followed.follower_id = ?
                          AND followed.followed_user_id = p.user_id
                    )
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM "like" AS already_liked
                    WHERE already_liked.user_id = ?
                      AND already_liked.post_id = p.id
                      AND already_liked.created_at < ?
                  )
                ORDER BY p.id
                """,
                (now_text, user_id, now_text, user_id, user_id, user_id, now_text),
            ).fetchall()

            author_rows = conn.execute(
                """
                SELECT p.user_id, COUNT(*) AS like_count
                FROM "like" AS l
                JOIN post AS p ON p.id = l.post_id
                WHERE l.user_id = ? AND l.created_at < ?
                GROUP BY p.user_id
                """,
                (user_id, now_text),
            ).fetchall()

        posts = tuple(
            Post(
                id=row["id"],
                user_id=row["user_id"],
                content=row["content"],
                created_at=row["created_at"],
            )
            for row in rows
        )
        return FeedContext(
            posts=posts,
            post_like_counts={row["id"]: row["like_count"] for row in rows},
            liked_author_counts={
                row["user_id"]: row["like_count"] for row in author_rows
            },
        )
