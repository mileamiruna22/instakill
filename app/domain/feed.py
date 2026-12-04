"""Domain values shared by feed ranking and the feed application service."""
from dataclasses import dataclass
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


@dataclass(frozen=True)
class FeedItem:
    post_id: int
    user_id: int
    content: str
    created_at: datetime
    score: float | None
