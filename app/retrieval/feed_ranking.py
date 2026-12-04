"""Pure feed scoring and top-k selection."""
import heapq
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone

from app.domain.feed import FeedItem, FeedSignals
from app.domain.models import Post

FRESHNESS_HALF_LIFE_DAYS = 7.0
SECONDS_PER_DAY = 24 * 60 * 60


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _post_id(post: Post) -> int:
    if post.id is None:
        raise ValueError("feed candidates must have ids")
    return post.id


def rank_feed(
    candidates: Iterable[Post],
    signals: Mapping[int, FeedSignals],
    now: datetime,
    weights: Mapping[str, float],
    limit: int,
) -> list[FeedItem]:
    """Rank candidates by weighted freshness, affinity, and popularity.

    Only the best ``limit`` items are retained by ``heapq.nsmallest``. Inputs
    are read-only; the function does not call the clock or perform I/O.
    """
    if limit <= 0:
        return []

    now_utc = _utc(now)
    half_life_seconds = FRESHNESS_HALF_LIFE_DAYS * SECONDS_PER_DAY

    def scored_items():
        for post in candidates:
            post_id = _post_id(post)
            if post.created_at is None:
                raise ValueError("feed candidates must have created_at values")
            post_time = _utc(post.created_at)
            age_seconds = max(0.0, (now_utc - post_time).total_seconds())
            freshness = 0.5 ** (age_seconds / half_life_seconds)
            post_signals = signals[post_id]
            score = (
                weights["freshness"] * freshness
                + weights["affinity"] * post_signals.affinity
                + weights["popularity"] * post_signals.popularity
            )
            yield FeedItem(
                post_id=post_id,
                user_id=post.user_id,
                content=post.content,
                created_at=post.created_at,
                score=float(score),
            )

    return heapq.nsmallest(
        limit,
        scored_items(),
        key=lambda item: (-item.score, item.post_id),
    )


def chronological_top_k(candidates: Iterable[Post], limit: int) -> list[Post]:
    """Return newest candidates first, breaking timestamp ties by ascending id."""
    if limit <= 0:
        return []

    def chronological_key(post: Post) -> tuple[float, int]:
        post_id = _post_id(post)
        if post.created_at is None:
            raise ValueError("feed candidates must have created_at values")
        return (-_utc(post.created_at).timestamp(), post_id)

    return heapq.nsmallest(limit, candidates, key=chronological_key)
