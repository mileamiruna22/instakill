"""SQLite reads needed to construct a user's feed candidates and signals."""
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timedelta, timezone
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

    def get_feed_context(
        self,
        user_id: int,
        now: datetime,
        include_learned_features: bool = False,
        popularity_days: int = 365,
    ) -> FeedContext | None:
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

            post_topics: dict[int, list[str]] = {}
            user_topic_counts: dict[str, int] = {}
            user_like_count = 0
            recent_post_like_counts: dict[int, int] = {}
            max_recent_like_count = 1
            max_lifetime_like_count = 1
            if include_learned_features:
                candidate_ids = [row["id"] for row in rows]
                for start in range(0, len(candidate_ids), 900):
                    batch = candidate_ids[start : start + 900]
                    placeholders = ",".join("?" for _ in batch)
                    topic_rows = conn.execute(
                        f"""
                        SELECT post_id, topic FROM post_topic
                        WHERE post_id IN ({placeholders})
                        ORDER BY post_id, topic
                        """,
                        batch,
                    ).fetchall()
                    for row in topic_rows:
                        post_topics.setdefault(row["post_id"], []).append(row["topic"])

                topic_rows = conn.execute(
                    """
                    SELECT pt.topic, COUNT(*) AS topic_count
                    FROM "like" AS l
                    JOIN post_topic AS pt ON pt.post_id = l.post_id
                    WHERE l.user_id = ? AND l.created_at < ?
                    GROUP BY pt.topic
                    """,
                    (user_id, now_text),
                ).fetchall()
                user_topic_counts = {
                    row["topic"]: row["topic_count"] for row in topic_rows
                }
                user_like_count = conn.execute(
                    'SELECT COUNT(*) FROM "like" WHERE user_id = ? AND created_at < ?',
                    (user_id, now_text),
                ).fetchone()[0]

                cutoff_text = _database_timestamp(
                    now - timedelta(days=popularity_days)
                )
                recent_rows = conn.execute(
                    """
                    SELECT post_id, COUNT(*) AS like_count
                    FROM "like"
                    WHERE created_at >= ? AND created_at < ?
                    GROUP BY post_id
                    """,
                    (cutoff_text, now_text),
                ).fetchall()
                recent_post_like_counts = {
                    row["post_id"]: row["like_count"] for row in recent_rows
                }
                max_recent_like_count = max(
                    recent_post_like_counts.values(), default=1
                )
                lifetime_max = conn.execute(
                    """
                    SELECT COALESCE(MAX(like_count), 0)
                    FROM (
                        SELECT COUNT(*) AS like_count
                        FROM "like"
                        WHERE created_at < ?
                        GROUP BY post_id
                    )
                    """,
                    (now_text,),
                ).fetchone()[0]
                max_lifetime_like_count = max(lifetime_max, 1)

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
            post_topics={
                post_id: tuple(topics) for post_id, topics in post_topics.items()
            },
            user_topic_counts=user_topic_counts,
            user_like_count=user_like_count,
            recent_post_like_counts=recent_post_like_counts,
            max_recent_like_count=max_recent_like_count,
            max_lifetime_like_count=max_lifetime_like_count,
        )
