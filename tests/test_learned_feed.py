from datetime import datetime, timedelta, timezone

import numpy as np

from app.adapters.like_model import NumpyLikeModel
from app.domain.feed import FeedContext
from app.domain.models import Post
from app.retrieval.learned_feed import build_learned_features, rank_scored_posts

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def test_learned_features_match_the_notebook_formulas():
    post = Post(
        id=1,
        user_id=2,
        content="topic post",
        created_at=NOW - timedelta(days=365),
    )
    context = FeedContext(
        posts=(post,),
        post_like_counts={1: 3},
        liked_author_counts={},
        post_topics={1: ("ai", "music")},
        user_topic_counts={"ai": 2, "music": 1, "other": 1},
        user_like_count=4,
        recent_post_like_counts={1: 2},
        max_recent_like_count=4,
        max_lifetime_like_count=7,
    )

    features = build_learned_features(
        context,
        user_id=5,
        now=NOW,
        half_life_days=365,
        activity_cap=500,
        age_cap_days=3650,
    )

    assert features.shape == (1, 6)
    assert np.allclose(
        features[0],
        [
            0.5,
            0.375,
            0.5,
            np.log1p(4) / np.log1p(500),
            np.log1p(3) / np.log1p(7),
            0.1,
        ],
    )


def test_learned_top_k_breaks_equal_probabilities_by_post_id():
    posts = [
        Post(id=9, user_id=2, content="later id", created_at=NOW),
        Post(id=2, user_id=3, content="earlier id", created_at=NOW),
    ]

    ranked = rank_scored_posts(posts, [0.75, 0.75], limit=1)

    assert [item.post_id for item in ranked] == [2]
    assert ranked[0].score == 0.75


def test_exported_model_reproduces_notebook_golden_predictions():
    model = NumpyLikeModel.load()
    features = np.array(
        [
            [0.020159, 0.15, 0.0, 0.222999, 0.518748, 0.675891],
            [0.387413, 0.1, 0.0, 0.222999, 0.0, 0.164167],
            [0.023264, 0.1, 0.0, 0.222999, 0.459336, 0.651094],
        ]
    )

    predictions = model.predict(features)

    assert np.allclose(predictions, [0.137416, 0.048149, 0.118435], atol=1e-6)
