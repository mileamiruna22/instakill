"""Seed a reproducible evaluation database from MovieLens latest-small."""
import argparse
import csv
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from app.db.database import SCHEMA

DEFAULT_DATA_DIR = Path("assignment/lab-04-build-the-feed/ml-latest-small")
DEFAULT_DB_PATH = Path("instakill-eval.db")
PUBLISHER_USERNAME = "movielens_catalog"


def _timestamp(value: str) -> str:
    return datetime.fromtimestamp(int(value), tz=timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S"
    )


def seed_movielens(
    data_dir: Path = DEFAULT_DATA_DIR,
    db_path: Path = DEFAULT_DB_PATH,
    replace: bool = False,
) -> tuple[int, int, int]:
    """Create users, movie posts, follows and 4+ rating likes in ``db_path``.

    The catalog is a single publisher, so each MovieLens item is a feed post.
    User follows are derived from their first positive rating of a catalog post.
    """
    ratings_path = data_dir / "ratings.csv"
    movies_path = data_dir / "movies.csv"
    if not ratings_path.is_file() or not movies_path.is_file():
        raise FileNotFoundError(
            f"MovieLens ratings.csv and movies.csv must exist in {data_dir}"
        )

    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists() and not replace:
        with sqlite3.connect(db_path) as conn:
            existing = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master "
                "WHERE type = 'table' AND name IN ('user', 'post', 'follow', 'like')"
            ).fetchone()[0]
            if existing:
                raise FileExistsError(
                    f"{db_path} already contains InstaKill tables; pass replace=True "
                    "or use a new --db path"
                )

    movies: dict[int, tuple[str, tuple[str, ...]]] = {}
    with movies_path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            movie_id = int(row["movieId"])
            genres = tuple(
                genre
                for genre in row["genres"].split("|")
                if genre and genre != "(no genres listed)"
            )
            movies[movie_id] = (row["title"], genres)

    first_seen: dict[int, int] = {}
    first_user_activity: dict[int, int] = {}
    positive_ratings: list[tuple[int, int, int]] = []
    with ratings_path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            user_id = int(row["userId"])
            movie_id = int(row["movieId"])
            timestamp = int(row["timestamp"])
            first_seen[movie_id] = min(
                timestamp, first_seen.get(movie_id, timestamp)
            )
            first_user_activity[user_id] = min(
                timestamp, first_user_activity.get(user_id, timestamp)
            )
            if float(row["rating"]) >= 4.0:
                positive_ratings.append((user_id, movie_id, timestamp))

    unknown_movies = set(first_seen) - movies.keys()
    if unknown_movies:
        raise ValueError(
            f"ratings.csv references {len(unknown_movies)} movie ids missing from movies.csv"
        )

    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA)
        if replace:
            conn.execute('DELETE FROM "like"')
            conn.execute("DELETE FROM follow")
            conn.execute("DELETE FROM post_topic")
            conn.execute("DELETE FROM post")
            conn.execute("DELETE FROM user")

        conn.executemany(
            "INSERT INTO user (username, created_at) VALUES (?, ?)",
            [
                (f"ml_user_{user_id:04d}", _timestamp(str(first_user_activity[user_id])))
                for user_id in sorted(first_user_activity)
            ],
        )
        user_ids = {
            int(username.removeprefix("ml_user_")): row_id
            for row_id, username in conn.execute(
                "SELECT id, username FROM user WHERE username LIKE 'ml_user_%'"
            )
        }
        publisher_created_at = min(first_seen.values())
        conn.execute(
            "INSERT INTO user (username, created_at) VALUES (?, ?)",
            (PUBLISHER_USERNAME, _timestamp(str(publisher_created_at))),
        )
        publisher_id = conn.execute(
            "SELECT id FROM user WHERE username = ?", (PUBLISHER_USERNAME,)
        ).fetchone()[0]

        post_ids: dict[int, int] = {}
        for movie_id in sorted(first_seen):
            title, genres = movies[movie_id]
            content = f"{title} [{', '.join(genres)}]" if genres else title
            cursor = conn.execute(
                """
                INSERT INTO post (user_id, content, created_at)
                VALUES (?, ?, ?)
                """,
                (publisher_id, content, _timestamp(str(first_seen[movie_id]))),
            )
            post_ids[movie_id] = int(cursor.lastrowid)
            conn.executemany(
                "INSERT INTO post_topic (post_id, topic) VALUES (?, ?)",
                [(post_ids[movie_id], genre) for genre in genres],
            )

        first_follow: dict[int, int] = {}
        for user_id, movie_id, timestamp in positive_ratings:
            if movie_id not in post_ids:
                continue
            conn.execute(
                'INSERT INTO "like" (user_id, post_id, created_at) VALUES (?, ?, ?)',
                (user_ids[user_id], post_ids[movie_id], _timestamp(str(timestamp))),
            )
            first_follow[user_id] = min(
                timestamp, first_follow.get(user_id, timestamp)
            )

        conn.executemany(
            """
            INSERT INTO follow (follower_id, followed_user_id, created_at)
            VALUES (?, ?, ?)
            """,
            [
                (user_ids[user_id], publisher_id, _timestamp(str(timestamp)))
                for user_id, timestamp in sorted(first_follow.items())
            ],
        )
        conn.commit()

        return (
            len(user_ids) + 1,
            len(post_ids),
            len(positive_ratings),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="replace existing InstaKill rows in the selected database",
    )
    args = parser.parse_args()
    users, posts, likes = seed_movielens(args.data_dir, args.db, args.replace)
    print(f"Seeded {users} users, {posts} movie posts, and {likes} likes into {args.db}.")


if __name__ == "__main__":
    main()
