"""Domain values shared by feed ranking and the feed application service."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Mapping

from app.domain.models import Post


@dataclass(frozen=True)
class FeedSignals:
    affinity: float
    popularity: float


@dataclass(frozen=True)
class FeedContext:
    posts: tuple[Post, ...]
    post_like_counts: Mapping[int, int]
    liked_author_counts: Mapping[int, int]
    post_topics: Mapping[int, tuple[str, ...]] = field(default_factory=dict)
    user_topic_counts: Mapping[str, int] = field(default_factory=dict)
    user_like_count: int = 0
    recent_post_like_counts: Mapping[int, int] = field(default_factory=dict)
    max_recent_like_count: int = 1
    max_lifetime_like_count: int = 1


@dataclass(frozen=True)
class FeedItem:
    post_id: int
    user_id: int
    content: str
    created_at: datetime
    score: float | None
