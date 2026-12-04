"""Application orchestration for feed candidate selection and ranking."""
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from app.domain.feed import FeedContext, FeedItem, FeedSignals
from app.domain.models import Post
from app.retrieval.learned_feed import build_learned_features, rank_scored_posts
from app.retrieval.feed_ranking import chronological_top_k, rank_feed

MIN_LIMIT = 1
MAX_LIMIT = 50
DEFAULT_LIMIT = 20
DEFAULT_STRATEGY = "for_you"
STRATEGIES = frozenset({"for_you", "chronological", "learned"})
DEFAULT_WEIGHTS: Mapping[str, float] = {
    "freshness": 0.30,
    "affinity": 0.50,
    "popularity": 0.20,
}


class FeedError(Exception):
    code = "feed_error"

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field


class FeedLimitOutOfRangeError(FeedError):
    code = "limit_out_of_range"


class InvalidFeedStrategyError(FeedError):
    code = "invalid_strategy"


class FeedUserNotFoundError(FeedError):
    code = "user_not_found"


class FeedUnavailableError(FeedError):
    code = "feed_unavailable"


class FeedRepository(Protocol):
    def get_feed_context(
        self,
        user_id: int,
        now: datetime,
        include_learned_features: bool = False,
        popularity_days: int = 365,
    ) -> FeedContext | None: ...


class LearnedFeedModel(Protocol):
    half_life_days: float
    popularity_days: int
    activity_cap: int
    age_cap_days: int

    def predict(self, features: NDArray[np.float64]) -> NDArray[np.float64]: ...


class FeedService:
    def __init__(
        self,
        repository: FeedRepository,
        clock: Callable[[], datetime] | None = None,
        learned_model: LearnedFeedModel | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._learned_model = learned_model

    def get_feed(
        self,
        user_id: int,
        limit: int = DEFAULT_LIMIT,
        strategy: str = DEFAULT_STRATEGY,
    ) -> list[FeedItem]:
        if type(limit) is not int or not MIN_LIMIT <= limit <= MAX_LIMIT:
            raise FeedLimitOutOfRangeError(
                f"limit must be between {MIN_LIMIT} and {MAX_LIMIT}",
                field="limit",
            )
        if strategy not in STRATEGIES:
            raise InvalidFeedStrategyError(
                "strategy must be 'for_you', 'chronological', or 'learned'",
                field="strategy",
            )

        model = None
        now = self._clock()
        if strategy == "learned":
            model = self._learned_model
            if model is None:
                raise FeedUnavailableError("learned feed model is not available")
            context = self._repository.get_feed_context(
                user_id,
                now,
                include_learned_features=True,
                popularity_days=model.popularity_days,
            )
        else:
            context = self._repository.get_feed_context(user_id, now)
        if context is None:
            raise FeedUserNotFoundError(
                f"user {user_id} does not exist",
                field="user_id",
            )

        if strategy == "chronological":
            posts = chronological_top_k(context.posts, limit)
            return [
                FeedItem(
                    post_id=_post_id(post),
                    user_id=post.user_id,
                    content=post.content,
                    created_at=post.created_at,
                    score=None,
                )
                for post in posts
            ]

        if model is not None:
            features = build_learned_features(
                context,
                user_id,
                now,
                half_life_days=model.half_life_days,
                activity_cap=model.activity_cap,
                age_cap_days=model.age_cap_days,
            )
            return rank_scored_posts(
                candidates=context.posts,
                scores=model.predict(features),
                limit=limit,
            )

        candidates = context.posts
        max_author_likes = max(
            (
                context.liked_author_counts.get(post.user_id, 0)
                for post in candidates
            ),
            default=0,
        )
        max_post_likes = max(
            (
                context.post_like_counts.get(_post_id(post), 0)
                for post in candidates
            ),
            default=0,
        )
        signals = {
            _post_id(post): FeedSignals(
                affinity=(
                    context.liked_author_counts.get(post.user_id, 0) / max_author_likes
                    if max_author_likes
                    else 0.0
                ),
                popularity=(
                    context.post_like_counts.get(_post_id(post), 0) / max_post_likes
                    if max_post_likes
                    else 0.0
                ),
            )
            for post in candidates
        }
        return rank_feed(candidates, signals, now, DEFAULT_WEIGHTS, limit)


def _post_id(post: Post) -> int:
    if post.id is None:
        raise ValueError("feed candidates must have ids")
    return post.id
