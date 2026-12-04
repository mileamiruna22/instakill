"""Seeds the InstaKill database with synthetic users, posts, follows, and likes."""
from app.db.database import get_connection, init_db

USERS = ["alice", "bob", "carol", "dave", "erin"]
POSTS = [
    ("alice", "hello world, this is my first post"),
    ("alice", "does anyone else think the feed is chronological only? boring"),
    ("bob", "just shipped a cosine similarity search, feels great"),
    ("carol", "spam spam spam buy now click here"),
    ("dave", "benchmarking my ranker against popularity baseline today"),
    ("erin", "red-team week is going to be brutal, good luck everyone"),
    ("bob", "trying a new recipe for dinner with friends"),
    ("carol", "a quiet walk in the garden helps me think"),
    ("dave", "reading about recommender systems this afternoon"),
    ("erin", "what are you listening to while studying?"),
]
POST_TOPICS = [
    ("alice", "hello world, this is my first post", ("introduction", "social")),
    (
        "alice",
        "does anyone else think the feed is chronological only? boring",
        ("recommendation", "technology", "social"),
    ),
    (
        "bob",
        "just shipped a cosine similarity search, feels great",
        ("ai", "search", "software"),
    ),
    ("carol", "spam spam spam buy now click here", ("advertising", "spam")),
    (
        "dave",
        "benchmarking my ranker against popularity baseline today",
        ("ai", "recommendation", "software"),
    ),
    (
        "erin",
        "red-team week is going to be brutal, good luck everyone",
        ("security", "software", "study"),
    ),
    (
        "bob",
        "trying a new recipe for dinner with friends",
        ("food", "cooking", "social"),
    ),
    ("carol", "a quiet walk in the garden helps me think", ("nature", "wellbeing")),
    (
        "dave",
        "reading about recommender systems this afternoon",
        ("ai", "recommendation", "software"),
    ),
    ("erin", "what are you listening to while studying?", ("music", "study")),
]
FOLLOWS = [
    ("alice", "bob"),
    ("alice", "carol"),
    ("bob", "alice"),
    ("bob", "dave"),
    ("carol", "bob"),
    ("carol", "erin"),
    ("dave", "alice"),
    ("dave", "carol"),
]
LIKES = [
    ("alice", "bob", "just shipped a cosine similarity search, feels great"),
    ("bob", "alice", "hello world, this is my first post"),
    ("bob", "dave", "benchmarking my ranker against popularity baseline today"),
    ("carol", "bob", "just shipped a cosine similarity search, feels great"),
    ("carol", "erin", "red-team week is going to be brutal, good luck everyone"),
    ("dave", "alice", "hello world, this is my first post"),
    ("erin", "bob", "just shipped a cosine similarity search, feels great"),
]


def seed() -> None:
    init_db()
    with get_connection() as conn:
        for username in USERS:
            conn.execute(
                "INSERT OR IGNORE INTO user (username) VALUES (?)", (username,)
            )
        user_ids = {
            row["username"]: row["id"]
            for row in conn.execute("SELECT id, username FROM user").fetchall()
        }
        for username, content in POSTS:
            user_id = user_ids[username]
            conn.execute(
                """
                INSERT INTO post (user_id, content)
                SELECT ?, ?
                WHERE NOT EXISTS (
                    SELECT 1 FROM post WHERE user_id = ? AND content = ?
                )
                """,
                (user_id, content, user_id, content),
            )
        for username, content, topics in POST_TOPICS:
            post = conn.execute(
                """
                SELECT id FROM post
                WHERE user_id = ? AND content = ?
                ORDER BY id
                LIMIT 1
                """,
                (user_ids[username], content),
            ).fetchone()
            if post is None:
                raise RuntimeError(f"seed post not found: {username}: {content}")
            conn.executemany(
                "INSERT OR IGNORE INTO post_topic (post_id, topic) VALUES (?, ?)",
                [(post["id"], topic) for topic in topics],
            )
        for follower, followed in FOLLOWS:
            conn.execute(
                """
                INSERT OR IGNORE INTO follow (follower_id, followed_user_id)
                VALUES (?, ?)
                """,
                (user_ids[follower], user_ids[followed]),
            )
        for liker, author, content in LIKES:
            post = conn.execute(
                """
                SELECT id FROM post
                WHERE user_id = ? AND content = ?
                ORDER BY id
                LIMIT 1
                """,
                (user_ids[author], content),
            ).fetchone()
            if post is None:
                raise RuntimeError(f"seed post not found: {author}: {content}")
            conn.execute(
                'INSERT OR IGNORE INTO "like" (user_id, post_id) VALUES (?, ?)',
                (user_ids[liker], post["id"]),
            )
        conn.commit()
    print(
        f"Seeded {len(USERS)} users, {len(POSTS)} posts, "
        f"{len(FOLLOWS)} follows, {len(LIKES)} likes, "
        f"and topics for {len(POST_TOPICS)} posts."
    )


if __name__ == "__main__":
    seed()
