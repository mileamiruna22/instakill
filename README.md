# InstaKill — Starter Repo

Mini social-media platform. Mandatory backend: Python + FastAPI + SQLite (default) / PostgreSQL (allowed). See the full brief and grading rubric in `masterplan.md` (course root).

The project currently includes `GET /health`, semantic `GET /search`, and the
Week 4 `GET /feed`. The existing Pydantic `User` / `Post` models and
service/repository boundaries are retained.

## Week 3 lab

The complete semantic-search lab package is in
[`assignment/lab-03-semantic-search/`](assignment/lab-03-semantic-search/).

The Week 4 lab package is in
[`assignment/lab-04-build-the-feed/`](assignment/lab-04-build-the-feed/).

## Running it

```bash
pip install -e ".[dev]"
python scripts/seed_db.py        # safe to rerun; seeded rows are inserted only once
uvicorn app.main:app --reload    # first start downloads the encoder model (~90 MB, needs internet)
# other terminal:
curl localhost:8000/health
curl "localhost:8000/search?q=cosine%20similarity&limit=3"
curl "localhost:8000/feed?user_id=1&limit=10&strategy=for_you"
curl "localhost:8000/feed?user_id=1&strategy=chronological"

python -m pytest
```

Seed the database **before** starting the server: the search index is built at startup from the posts that exist at that moment.

## Semantic search (Week 3)

`GET /search?q=<text>&limit=<1..20>` returns the posts closest in meaning to the query. The full request/response/error contract is in [`docs/api-contract.md`](docs/api-contract.md).

How the code is split (each layer only knows the one next to it):

| Layer | File | Responsibility |
|-------|------|----------------|
| HTTP edge | `app/api/search.py`, `app/api/errors.py` | Parse `q` / `limit`, format the JSON response and the error envelope. |
| Application service | `app/services/search_service.py` | Validate input, hold the in-memory index, coordinate the pieces below. |
| Pure retrieval | `app/retrieval/similarity.py` | Cosine similarity and deterministic top-*k* in NumPy (score descending, then `post_id` ascending). No I/O, no model. |
| Model adapter | `app/adapters/encoder.py` | The only code that imports `sentence-transformers` (`all-MiniLM-L6-v2`, CPU). |
| Repository | `app/db/post_repository.py` | The only search code that reads SQLite. |

**Where the index is built.** In `app/main.py`, inside `lifespan` (the application start-up hook): it creates a `SearchService`, then calls `search_service.build_index()`. That reads every post from SQLite, encodes all post texts with the model, and keeps the vectors in memory. The model is loaded at that moment, so start-up takes a few seconds.

**How a new post would refresh it.** `build_index()` can be called again at any time: it re-reads all posts and swaps in a complete new index in one step, so searches never see a half-built index. When post creation is implemented, the create-post code should call `search_service.build_index()` afterwards (simple, fine for a small corpus). A later optimization is an `add_post()` that encodes only the new post and appends one row, instead of re-encoding everything. Until then, posts added after start-up are not searchable.

## Feed (Week 4)

`GET /feed?user_id=<id>&limit=<1..50>&strategy=for_you|chronological` returns a
ranked or chronological feed. The implementation is separated by boundary:

| Layer | File | Responsibility |
|-------|------|----------------|
| HTTP edge | `app/api/feed.py`, `app/api/errors.py` | Parse query parameters and format responses/errors. |
| Application service | `app/services/feed_service.py` | Validate requests, normalize signals, and coordinate ranking. |
| Pure ranking | `app/retrieval/feed_ranking.py` | Weighted score and heap-based top-*k*, with no I/O or clock calls. |
| Repository | `app/db/feed_repository.py` | Read users, follows, posts, and likes; select eligible candidates from SQLite. |

`for_you` candidates are posts from followed authors, excluding the reader's
own posts, already-liked posts, and posts created after the request time. If a
user follows nobody, the candidate pool falls back to all other users' eligible
posts; if followed authors have no eligible posts, the feed is empty.

The score is `0.30 * freshness + 0.50 * affinity + 0.20 * popularity`.
Freshness is `0.5 ** (age_days / 7)`. Affinity is the reader's prior likes of
the candidate author's posts, divided by the largest such count among current
candidates. Popularity is the candidate post's prior like count, divided by
the largest candidate post count. Both normalized signals are in `[0, 1]`;
the weights favor personal relevance, then new posts, with popularity as a
smaller tie-shaping signal.

For `C` candidates and a requested limit `k`, scoring and heap-based selection
take `O(C log k)` time. The request materializes candidate/signal data, so its
memory is `O(C)` overall and `O(k)` for the top-*k* heap. The first
precomputation would be per-post like counts, since popularity is shared by
all users; a cached timestamp can also reduce freshness work.


## Milestones (see masterplan.md for full details)

W1 Repo+API → W3 CRUD+DB and semantic search → W4 feed v0 → W7 baseline+eval plan → W9 ML+pretrained feature → W11 profile+optimize → W13 feature freeze+E2E → W14 red-team+Demo Day.

At the end of each week: a demonstrable commit/tag.
