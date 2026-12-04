from copy import deepcopy
from datetime import datetime, timedelta, timezone

from app.domain.feed import FeedSignals
from app.domain.models import Post
from app.retrieval.feed_ranking import chronological_top_k, rank_feed

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def post(post_id: int, created_at: datetime, content: str | None = None) -> Post:
    return Post(
        id=post_id,
        user_id=post_id + 100,
        content=content or f"post {post_id}",
        created_at=created_at,
    )


def test_rank_feed_sorts_by_score_then_ascending_post_id():
    candidates = [
        post(9, NOW),
        post(5, NOW),
        post(2, NOW),
    ]
    signals = {
        9: FeedSignals(affinity=0.5, popularity=0.0),
        5: FeedSignals(affinity=0.5, popularity=0.0),
        2: FeedSignals(affinity=0.5, popularity=0.0),
    }

    ranked = rank_feed(
        candidates,
        signals,
        NOW,
        {"freshness": 0.0, "affinity": 1.0, "popularity": 0.0},
        limit=2,
    )

    assert [item.post_id for item in ranked] == [2, 5]
    assert [item.score for item in ranked] == [0.5, 0.5]


def test_rank_feed_uses_freshness_and_is_deterministic_without_mutating_inputs():
    candidates = [
        post(2, NOW - timedelta(days=7)),
        post(1, NOW),
    ]
    signals = {
        1: FeedSignals(affinity=0.0, popularity=0.0),
        2: FeedSignals(affinity=0.0, popularity=0.0),
    }
    original_candidates = deepcopy(candidates)
    original_signals = deepcopy(signals)
    weights = {"freshness": 1.0, "affinity": 0.0, "popularity": 0.0}

    first = rank_feed(candidates, signals, NOW, weights, limit=2)
    second = rank_feed(candidates, signals, NOW, weights, limit=2)

    assert [item.post_id for item in first] == [1, 2]
    assert [item.score for item in first] == [1.0, 0.5]
    assert first == second
    assert candidates == original_candidates
    assert signals == original_signals


def test_chronological_top_k_uses_newest_then_ascending_post_id():
    candidates = [
        post(7, NOW - timedelta(days=1)),
        post(9, NOW),
        post(3, NOW),
    ]

    assert [item.id for item in chronological_top_k(candidates, 2)] == [3, 9]
    assert [item.id for item in candidates] == [7, 9, 3]
