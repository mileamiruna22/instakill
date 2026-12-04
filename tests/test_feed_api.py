import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.adapters.like_model import NumpyLikeModel
from app.api.feed import get_feed_service
from app.db import database
from app.db.feed_repository import SqliteFeedRepository
from app.main import app
from app.services.feed_service import FeedService
from scripts import seed_db

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "feed.db"
    monkeypatch.setattr(database, "DB_PATH", database_path)
    seed_db.seed()

    conn = sqlite3.connect(database_path)
    conn.execute("UPDATE post SET created_at = '2026-11-28 11:00:00' WHERE id = 7")
    conn.execute("UPDATE post SET created_at = '2026-11-29 11:00:00' WHERE id = 4")
    conn.execute("UPDATE post SET created_at = '2026-11-30 10:00:00' WHERE id = 8")
    conn.execute(
        "UPDATE post SET created_at = '2026-11-30 11:00:00' "
        "WHERE id IN (1, 2, 3, 5, 6, 9, 10)"
    )
    conn.execute("UPDATE \"like\" SET created_at = '2026-11-30 11:00:00'")
    conn.commit()
    conn.close()

    service = FeedService(
        SqliteFeedRepository(),
        clock=lambda: NOW,
        learned_model=NumpyLikeModel.load(),
    )
    app.dependency_overrides[get_feed_service] = lambda: service
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_feed_returns_seeded_candidates_and_excludes_own_liked_and_unfollowed_posts(client):
    response = client.get("/feed", params={"user_id": 1})

    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == 1
    assert body["strategy"] == "for_you"
    assert [item["post_id"] for item in body["posts"]] == [7, 8, 4]
    assert all(
        {"post_id", "user_id", "content", "created_at", "score"} <= set(item)
        for item in body["posts"]
    )
    assert all(isinstance(item["score"], (int, float)) for item in body["posts"])
    assert {item["user_id"] for item in body["posts"]} == {2, 3}


def test_chronological_strategy_orders_newest_first_and_omits_score(client):
    response = client.get(
        "/feed",
        params={"user_id": 1, "strategy": "chronological", "limit": 1},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["strategy"] == "chronological"
    assert [item["post_id"] for item in body["posts"]] == [8]
    assert "score" not in body["posts"][0]


def test_learned_strategy_uses_seeded_topics_and_returns_ordered_probabilities(client):
    response = client.get(
        "/feed",
        params={"user_id": 1, "strategy": "learned", "limit": 10},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["strategy"] == "learned"
    assert {item["post_id"] for item in body["posts"]} == {7, 8, 4}
    assert all(
        isinstance(item["score"], (int, float)) and 0.0 <= item["score"] <= 1.0
        for item in body["posts"]
    )
    assert body["posts"] == sorted(
        body["posts"],
        key=lambda item: (-item["score"], item["post_id"]),
    )


def test_learned_strategy_reports_unavailable_model_instead_of_falling_back(client):
    service = FeedService(SqliteFeedRepository(), clock=lambda: NOW)
    app.dependency_overrides[get_feed_service] = lambda: service

    response = client.get(
        "/feed",
        params={"user_id": 1, "strategy": "learned"},
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "feed_unavailable"


def test_repository_builds_user_and_candidate_topic_features(client):
    context = SqliteFeedRepository().get_feed_context(
        user_id=1,
        now=NOW,
        include_learned_features=True,
        popularity_days=365,
    )

    assert context is not None
    assert context.user_like_count == 1
    assert context.user_topic_counts == {"ai": 1, "search": 1, "software": 1}
    assert set(context.post_topics[7]) == {"food", "cooking", "social"}


@pytest.mark.parametrize(
    ("params", "expected_field"),
    [
        ({}, "user_id"),
        ({"user_id": 1, "limit": 0}, "limit"),
        ({"user_id": 1, "limit": 51}, "limit"),
        ({"user_id": 1, "strategy": "random"}, "strategy"),
    ],
)
def test_invalid_feed_parameters_return_clear_client_errors(
    client, params, expected_field
):
    response = client.get("/feed", params=params)

    assert response.status_code == 422
    assert response.json()["error"]["field"] == expected_field


def test_unknown_user_returns_404(client):
    response = client.get("/feed", params={"user_id": 999})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "user_not_found"


def test_limit_of_50_is_accepted(client):
    response = client.get("/feed", params={"user_id": 1, "limit": 50})

    assert response.status_code == 200
    assert len(response.json()["posts"]) <= 50


def test_user_with_no_follows_gets_global_cold_start_candidates(client):
    response = client.get("/feed", params={"user_id": 5, "strategy": "chronological"})

    assert response.status_code == 200
    post_ids = [item["post_id"] for item in response.json()["posts"]]
    assert post_ids
    assert 6 not in post_ids and 10 not in post_ids
    assert all(
        feed_item["user_id"] != 5 for feed_item in response.json()["posts"]
    )
