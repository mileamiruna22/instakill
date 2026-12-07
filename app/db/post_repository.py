"""Database reads for posts. The only search-related module that talks to SQLite."""
from collections.abc import Callable
from contextlib import closing
import sqlite3

from app.db.database import get_connection
from app.domain.models import Post, SpamStatus


class SqlitePostRepository:
    def __init__(self, connect: Callable[[], sqlite3.Connection] = get_connection) -> None:
        self._connect = connect

    def list_posts(self) -> list[Post]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, user_id, content, created_at, spam_status "
                "FROM post ORDER BY id"
            ).fetchall()
        return [Post(**dict(row)) for row in rows]

    def user_exists(self, user_id: int) -> bool:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT 1 FROM user WHERE id = ?", (user_id,)
            ).fetchone()
        return row is not None

    def get_post(self, post_id: int) -> Post | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT id, user_id, content, created_at, spam_status
                FROM post WHERE id = ?
                """,
                (post_id,),
            ).fetchone()
        return Post(**dict(row)) if row is not None else None

    def create_post(self, post: Post, spam_status: SpamStatus) -> Post:
        with closing(self._connect()) as conn:
            cursor = conn.execute(
                """
                INSERT INTO post (user_id, content, spam_status)
                VALUES (?, ?, ?)
                """,
                (post.user_id, post.content, spam_status),
            )
            conn.commit()
            row = conn.execute(
                """
                SELECT id, user_id, content, created_at, spam_status
                FROM post WHERE id = ?
                """,
                (cursor.lastrowid,),
            ).fetchone()
        if row is None:
            raise RuntimeError("created post could not be read back")
        return Post(**dict(row))

    def update_content(
        self, post_id: int, content: str, spam_status: SpamStatus
    ) -> Post | None:
        with closing(self._connect()) as conn:
            cursor = conn.execute(
                "UPDATE post SET content = ?, spam_status = ? WHERE id = ?",
                (content, spam_status, post_id),
            )
            if cursor.rowcount == 0:
                conn.rollback()
                return None
            conn.commit()
            row = conn.execute(
                """
                SELECT id, user_id, content, created_at, spam_status
                FROM post WHERE id = ?
                """,
                (post_id,),
            ).fetchone()
        if row is None:
            return None
        return Post(**dict(row))