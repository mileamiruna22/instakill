"""Pure feature construction and top-k ranking for the learned feed."""
import heapq
import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone

import numpy as np
from numpy.typing import NDArray

from app.domain.feed import FeedContext, FeedItem
from app.domain.models import Post

FEATURES = (
    "freshness",
    "affinity",
    "popularity",
    "activity",
    "lifetime",
    "age",
)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def build_learned_features(
    context: FeedContext,
    user_id: int,
    now: datetime,
    half_life_days: float,
    activity_cap: int,
    age_cap_days: int,
) -> NDArray[np.float64]:
    """Build the notebook's six signals in their trained order, without I/O."""
    if half_life_days <= 0 or activity_cap <= 0 or age_cap_days <= 0:
        raise ValueError("learned model feature constants must be positive")

    posts = context.posts
    if not posts:
        return np.empty((0, len(FEATURES)), dtype=np.float64)

    now_utc = _utc(now)
    topic_counts: Mapping[str, int] = context.user_topic_counts
    total_topics = sum(topic_counts.values())
    activity = min(
        1.0,
        math.log1p(context.user_like_count) / math.log1p(activity_cap),
    )
    max_recent = max(context.max_recent_like_count, 1)
    max_lifetime = max(context.max_lifetime_like_count, 1)
    features: list[list[float]] = []

    for post in posts:
        if post.id is None or post.created_at is None:
            raise ValueError("learned feed candidates must have ids and created_at values")

        age_days = max(
            0.0,
            (now_utc - _utc(post.created_at)).total_seconds() / 86_400,
        )
        topics = context.post_topics.get(post.id, ())
        affinity = (
            sum(topic_counts.get(topic, 0) for topic in topics)
            / (total_topics * max(len(topics), 1))
            if total_topics
            else 0.0
        )
        recent_likes = context.recent_post_like_counts.get(post.id, 0)
        lifetime_likes = context.post_like_counts.get(post.id, 0)
        features.append(
            [
                0.5 ** (age_days / half_life_days),
                affinity,
                recent_likes / max_recent,
                activity,
                math.log1p(lifetime_likes) / math.log1p(max_lifetime),
                min(1.0, age_days / age_cap_days),
            ]
        )

    return np.asarray(features, dtype=np.float64)


def rank_scored_posts(
    candidates: Sequence[Post],
    scores: Sequence[float],
    limit: int,
) -> list[FeedItem]:
    """Return probability-ranked feed items, breaking equal scores by post id."""
    if limit <= 0:
        return []
    if len(candidates) != len(scores):
        raise ValueError("each learned feed candidate must have exactly one score")

    items: list[FeedItem] = []
    for post, raw_score in zip(candidates, scores, strict=True):
        if post.id is None or post.created_at is None:
            raise ValueError("learned feed candidates must have ids and created_at values")
        score = float(raw_score)
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError("learned feed scores must be finite probabilities")
        items.append(
            FeedItem(
                post_id=post.id,
                user_id=post.user_id,
                content=post.content,
                created_at=post.created_at,
                score=score,
            )
        )

    return heapq.nsmallest(
        limit,
        items,
        key=lambda item: (-item.score, item.post_id),
    )
