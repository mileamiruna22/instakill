# InstaKill — Starter Repo

Mini social-media platform. Mandatory backend: Python + FastAPI + SQLite (default) / PostgreSQL (allowed). See the full brief and grading rubric in `masterplan.md` (course root).

The project includes `GET /health`, semantic `GET /search`, the Week 4
`GET /feed`, and Week 9 post submission, humor suggestions, and spam
moderation. The existing Pydantic `User` / `Post` models and
service/repository boundaries are retained.

## Week 3 lab

The complete semantic-search lab package is in
[`assignment/lab-03-semantic-search/`](assignment/lab-03-semantic-search/).

The Week 4 lab package is in
[`assignment/lab-04-build-the-feed/`](assignment/lab-04-build-the-feed/).

The Week 5 neural-network lab package is in
[`assignment/lab-05-neural-networks/`](assignment/lab-05-neural-networks/).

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
curl "localhost:8000/feed?user_id=1&strategy=learned"

python -m pytest
```

Seed the database **before** starting the server: the search index is built at startup from the posts that exist at that moment.

## Week 7 — Offline feed evaluation

The evaluation does not change `GET /feed`. It replays the existing
`chronological`, `for_you`, and `learned` strategies through the same
`FeedService` used by the API, and adds `popularity` only as an offline
baseline. The time-split and reporting rules are in
[`docs/evaluation-protocol.md`](docs/evaluation-protocol.md).

Install the optional plotting tools, then create a separate evaluation database
from the MovieLens files downloaded for Weeks 4–6. This keeps the ordinary
`instakill.db` and its data untouched:

```bash
pip install -e ".[dev,eval]"
python scripts/seed_movielens.py \
  --data-dir assignment/lab-04-build-the-feed/ml-latest-small \
  --db instakill-eval.db
python scripts/evaluate.py --db instakill-eval.db --seed 42 --out reports/
```

The evaluator writes `reports/eval_results.csv`,
`reports/baseline_table.md`, and the self-contained
`reports/dashboard.html`. The default evaluation cut-off is the 80th percentile
of likes. To reproduce the committed baseline table, use the same MovieLens
files and arguments recorded in its metadata. MovieLens data and the generated
feature table are not committed; the evaluation reports are.

## Week 9 — Local rewrites and spam moderation

`POST /funnyfy` returns an unsaved rewrite suggestion using the `propose_rewrite`
tool schema. `POST /posts` and `PATCH /posts/{id}` keep posts even when
moderation flags them; the response includes `spam_status` (`ok`, `spam`, or
`unchecked`). `POST /moderation/check` runs both the local specialist and LLM
filters for comparison. The API never executes model-generated text or tools
from a post, and the spam LLM receives the post only as data.

Configuration is read from the environment:

| Variable | Default | Meaning |
|---|---|---|
| `LLM_URL` | `http://localhost:1234/v1/chat/completions` | OpenAI-compatible local chat-completions endpoint |
| `LLM_MODEL` | `google/gemma-4-e2b` | Model identifier sent to the local server |
| `LLM_TIMEOUT_SECONDS` | `30` | Request timeout for the local server |
| `SPAM_FILTER` | `classifier` | Filter used for post create/edit: `classifier`, `llm`, or `off` |

The specialist model is loaded lazily on the first classifier check, runs on
CPU, and is never loaded by the database seeder. With `SPAM_FILTER=off`, posts
are saved as `unchecked`. LLM errors also leave posts publishable as
`unchecked`; `/funnyfy` reports server failures as `503` and invalid tool calls
as `502`. Configure and start a local Ollama or LM Studio server before using
the LLM-backed endpoints. The tests inject fake filters and do not need a model
or network connection.

See [`docs/moderation.md`](docs/moderation.md) for the filter choice, failure
behavior, prompt-injection boundary, and benchmark status. Run the provided
Week 9 lab notebook to measure filter quality and latency on its fixed posts.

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

`GET /feed?user_id=<id>&limit=<1..50>&strategy=for_you|chronological|learned`
returns a hand-ranked, learned, or chronological feed. The implementation is
separated by boundary:

| Layer | File | Responsibility |
|-------|------|----------------|
| HTTP edge | `app/api/feed.py`, `app/api/errors.py` | Parse query parameters and format responses/errors. |
| Application service | `app/services/feed_service.py` | Validate requests, normalize signals, and coordinate ranking. |
| Pure ranking | `app/retrieval/feed_ranking.py`, `app/retrieval/learned_feed.py` | Weighted or learned scores and deterministic top-*k*, with no I/O. |
| Repository | `app/db/feed_repository.py` | Read users, follows, posts, and likes; select eligible candidates from SQLite. |
| Model adapter | `app/adapters/like_model.py` | Load the NumPy model and saved normalization values from `app/models/like_model.npz`. |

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

`learned` applies the Week 5 MLP to six features in the exact order used during
training: freshness, topic affinity, recent popularity, user activity,
lifetime popularity, and age. Its feature constants and standardization values
come from the exported model; the formulas and API contract are documented in
[`docs/api-contract.md`](docs/api-contract.md). Topic affinity uses the
`post_topic` table and the reader's topics from previously liked posts. Seeded
posts have topics; new posts need topic metadata for personalized affinity.
The model is loaded during application startup. There is no fallback to
another ranker if the model cannot be loaded.

For `C` candidates and a requested limit `k`, the hand-ranked path takes
`O(C log k)` time. The learned path adds a vectorized `O(C * 6 * H)` forward
pass, for `O(C * 6 * H + C log k)` total. Candidate data uses `O(C)` memory;
the model's hidden activations use `O(C * H)`, and top-*k* selection uses
`O(k)`. The first precomputation would be per-post like counts, since
popularity is shared by all users; cached topic profiles would also avoid
recounting each user's liked topics.


## Milestones (see masterplan.md for full details)

W1 Repo+API → W3 CRUD+DB and semantic search → W4 feed v0 → W7 baseline+eval plan → W9 ML+pretrained feature → W11 profile+optimize → W13 feature freeze+E2E → W14 red-team+Demo Day.

At the end of each week: a demonstrable commit/tag.
