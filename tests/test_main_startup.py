from fastapi.testclient import TestClient

import app.main as main
from app.db import database
from scripts import seed_db


def test_startup_loads_learned_model_without_loading_sentence_transformer(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "startup.db")
    seed_db.seed()

    class SearchServiceStub:
        def __init__(self, repository, encoder):
            self.repository = repository
            self.encoder = encoder

        def build_index(self):
            return None

    monkeypatch.setattr(main, "SearchService", SearchServiceStub)
    monkeypatch.setattr(main, "SentenceTransformerEncoder", lambda: object())

    with TestClient(main.app) as client:
        response = client.get("/feed", params={"user_id": 1, "strategy": "learned"})

    assert response.status_code == 200
    assert response.json()["strategy"] == "learned"
    assert response.json()["posts"]
