# API contract

| Endpoint        | Status                      |
|-----------------|-----------------------------|
| `GET /health`   | Implemented                 |
| `GET /search`   | **Implemented** (Week 3)    |
| `GET /feed`     | **Implemented** (Week 4)    |
| `POST /posts`   | **Implemented** (Week 9)    |
| `PATCH /posts/{id}` | **Implemented** (Week 9) |
| `POST /funnyfy` | **Implemented** (Week 9)    |
| `POST /moderation/check` | **Implemented** (Week 9) |

## Error envelope

Every error response, from any endpoint, has this shape:

```json
{
  "error": {
    "code": "query_empty",
    "message": "q must not be empty",
    "field": "q"
  }
}
```

`code` is stable and meant for programs; `message` is for humans and may change; `field` names the offending request parameter and is `null` when no single field applies.

## `GET /search` — semantic search over posts

Returns the posts whose meaning is closest to the query, best first. Matching uses embeddings from a pretrained sentence encoder and cosine similarity, so a query like `cheap dinner` can find a post about a "budget-friendly restaurant" even when no words overlap.

### Request

```http
GET /search?q=cheap%20dinner&limit=5
```

| Query parameter | Type    | Required | Default | Rules |
|-----------------|---------|----------|---------|-------|
| `q`             | string  | yes      | —       | Not empty and not only whitespace. Missing and empty are treated the same way. |
| `limit`         | integer | no       | `10`    | Whole number from 1 to 20, inclusive. |

### Successful response — `200 OK`

```json
{
  "query": "cheap dinner",
  "results": [
    {
      "post_id": 3,
      "user_id": 2,
      "content": "just shipped a cosine similarity search, feels great",
      "score": 0.6123724356957945
    }
  ]
}
```

| Field                    | Type    | Notes |
|--------------------------|---------|-------|
| `query`                  | string  | The `q` value exactly as the client sent it (not stripped). |
| `results`                | array   | At most `limit` items; empty when no posts are indexed. |
| `results[].post_id`      | integer | Id of the post. |
| `results[].user_id`      | integer | Author of the post. |
| `results[].content`      | string  | Post text. |
| `results[].score`        | number  | Cosine similarity, between -1 and 1 (higher = closer in meaning). |

**Ordering:** by `score` descending. Posts with exactly equal scores are ordered by `post_id` ascending, so the same request always returns the same order.

**Index freshness:** the search index is built once when the application starts. Posts added afterwards do not appear in results until the index is rebuilt (see the README).

### Error responses

| HTTP status | `code`               | `field`  | When |
|-------------|----------------------|----------|------|
| 422         | `query_empty`        | `q`      | `q` is missing, empty, or only whitespace. |
| 422         | `limit_out_of_range` | `limit`  | `limit` is an integer outside 1..20. |
| 422         | `invalid_request`    | `limit`  | `limit` is not an integer (e.g. `limit=abc`). |
| 503         | `index_not_ready`    | `null`   | The search index has not been built (the application did not finish starting up). |

Evaluation order: parameter types first (`invalid_request`), then `q`, then `limit`.

Examples:

```http
GET /search?q=

422 Unprocessable Entity
{"error": {"code": "query_empty", "message": "q must not be empty", "field": "q"}}
```

```http
GET /search?q=cheap%20dinner&limit=99

422 Unprocessable Entity
{"error": {"code": "limit_out_of_range", "message": "limit must be between 1 and 20", "field": "limit"}}
```

## `GET /feed` — personalized or chronological feed

Returns up to `limit` eligible posts for an existing user. `for_you` ranks them
with freshness, author affinity, and popularity; `learned` ranks them with the
Week 5 NumPy model; `chronological` returns newest posts first as a baseline.

### Request

```http
GET /feed?user_id=1&limit=10&strategy=learned
```

| Query parameter | Type    | Required | Default       | Rules |
|-----------------|---------|----------|---------------|-------|
| `user_id`       | integer | yes      | —             | Must identify an existing user. |
| `limit`         | integer | no       | `20`          | Whole number from 1 to 50, inclusive. |
| `strategy`      | string  | no       | `for_you`     | `for_you`, `chronological`, or `learned`. |

### Successful response — `200 OK`

```json
{
  "user_id": 1,
  "strategy": "learned",
  "posts": [
    {
      "post_id": 3,
      "user_id": 2,
      "content": "just shipped a cosine similarity search, feels great",
      "created_at": "2026-12-01T10:00:00",
      "score": 0.84
    }
  ]
}
```

Each post contains `post_id`, the author's `user_id`, `content`, and
`created_at`. `for_you` and `learned` posts also include a numeric `score`
between 0 and 1. For `learned`, the score is the model's predicted probability
of a like. Chronological posts omit `score`.

**Candidates:** posts created no later than the request time, authored by
someone other than the requesting user, and not already liked by that user.
When the user follows at least one account, only posts from followed authors
are candidates. A user who follows nobody gets a cold-start feed from all
other users' eligible posts. If a user follows accounts but none has an
eligible post, the result is empty rather than falling back to unrelated
authors.

**Signals and default score:**

```text
freshness  = 0.5 ** (age_in_days / 7)
affinity   = reader's prior likes of the author / largest such count among candidates
popularity = post's prior like count / largest candidate post like count
score      = 0.30 * freshness + 0.50 * affinity + 0.20 * popularity
```

Only likes created before the request time contribute to affinity or
popularity. Each normalized signal is in `[0, 1]`. Results are ordered by
score descending; equal scores use ascending `post_id`. Chronological results
are ordered by `created_at` descending, then `post_id` ascending.

### Learned strategy

The `learned` strategy uses the NumPy MLP exported by
`assignment/lab-05-neural-networks/week05.ipynb`. It consumes six signals in
the saved order and applies the saved training mean and standard deviation:

```text
freshness  = 0.5 ** (age_days / half_life_days)
affinity   = sum(user topic counts for this post's topics)
             / (total user topic counts * max(number of post topics, 1))
popularity = recent post likes / maximum recent likes for any post
activity   = min(1, log1p(user likes) / log1p(activity_cap))
lifetime   = log1p(post likes) / log1p(maximum lifetime likes for any post)
age        = min(1, age_days / age_cap_days)
```

`half_life_days`, `activity_cap`, and `age_cap_days` are stored in the model;
recent popularity uses the model's stored `popularity_days`. Topic counts are
derived from topics on posts the reader liked before the request time. Topics
are stored in `post_topic`; a new post needs topic metadata before it can have
non-zero affinity. The model file is loaded at application startup from
`app/models/like_model.npz`. Learned results are ordered by predicted
probability descending, then `post_id` ascending.

### Error responses

Errors use the shared [error envelope](#error-envelope).

| HTTP status | `code`               | `field`    | When |
|-------------|----------------------|------------|------|
| 422         | `invalid_request`    | `user_id`  | `user_id` is missing or is not an integer. |
| 422         | `invalid_request`    | `limit`    | `limit` is not an integer. |
| 422         | `limit_out_of_range` | `limit`    | `limit` is outside 1..50. |
| 422         | `invalid_strategy`   | `strategy` | Strategy is not `for_you`, `chronological`, or `learned`. |
| 404         | `user_not_found`     | `user_id`  | No user exists with the given id. |
| 503         | `feed_unavailable`   | `null`     | The learned model is not available to the feed service. |

Examples:

```http
GET /feed?user_id=1&limit=0

422 Unprocessable Entity
{"error": {"code": "limit_out_of_range", "message": "limit must be between 1 and 50", "field": "limit"}}
```

```http
GET /feed?user_id=999

404 Not Found
{"error": {"code": "user_not_found", "message": "user 999 does not exist", "field": "user_id"}}
```

## `POST /posts` — create a post

Creates a post on behalf of an existing user. Spam is flagged, never rejected;
when moderation is disabled or fails, the post is still stored as unchecked.

### Request

`Content-Type: application/json`

```json
{
  "user_id": 1,
  "content": "hello world, this is my first post"
}
```

| Field     | Type    | Required | Rules |
|-----------|---------|----------|-------|
| `user_id` | integer | yes      | Must be the `id` of an existing user. |
| `content` | string  | yes      | Surrounding whitespace is stripped. After stripping: not empty, at most 280 characters. |

There is no authentication in this version, so the author is named explicitly in the body.

### Successful response — `201 Created`

```json
{
  "id": 7,
  "user_id": 1,
  "content": "hello world, this is my first post",
  "created_at": "2026-10-19T09:30:00Z",
  "spam_status": "ok"
}
```

`content` is the stripped content that was stored, which may differ from the request.
`spam_status` is one of `ok`, `spam`, or `unchecked`.

### Error responses

Errors use the [error envelope](#error-envelope) defined at the top of this document.

```json
{
  "error": {
    "code": "content_empty",
    "message": "content must not be empty",
    "field": "content"
  }
}
```

| HTTP status | `code`             | `field`              | When |
|-------------|--------------------|----------------------|------|
| 422         | `invalid_request`  | field name or `null` | Body is not valid JSON, a required field is missing, or a field has the wrong type. |
| 422         | `content_empty`    | `content`            | `content` is empty or only whitespace. |
| 422         | `content_too_long` | `content`            | `content` is longer than 280 characters after stripping. |
| 404         | `author_not_found` | `user_id`            | No user exists with the given `user_id`. |

Evaluation order: request shape, then `content` rules, then author lookup. Only the first problem is reported.

## `PATCH /posts/{id}` — update post content

Updates the content of an existing post and rechecks the new content with the
configured spam filter. The post remains stored if it is flagged or moderation
fails. This request does not change the author.

```http
PATCH /posts/7
Content-Type: application/json
```

```json
{"content": "updated post text"}
```

The `200 OK` response is the updated post using the same shape as `POST /posts`,
including its new `spam_status`. Content validation errors match `POST /posts`;
`404 post_not_found` is returned when the id does not exist.

| HTTP status | `code`             | `field`    | When |
|-------------|--------------------|------------|------|
| 422         | `invalid_request`  | field name | Path id or body is invalid. |
| 422         | `content_empty`    | `content`  | Content is empty or only whitespace. |
| 422         | `content_too_long` | `content`  | Content exceeds 280 characters after stripping. |
| 404         | `post_not_found`   | `post_id`  | The post does not exist. |

## `POST /funnyfy` — suggest a humorous rewrite

Sends a 1–500 character `text` to the configured local model. The model must
call the `propose_rewrite` tool, whose argument schema is generated from a
Pydantic model. The endpoint returns a suggestion only; it does not save or
publish it.

```json
{"text": "My code has bugs."}
```

```json
{
  "original": "My code has bugs.",
  "rewritten": "My code has trust issues.",
  "style": "pun",
  "model": "google/gemma-4-e2b"
}
```

`style` is `pun`, `sarcasm`, or `absurd`; `rewritten` is 1–500 characters.
Empty or whitespace-only text and invalid request shapes return
`422 invalid_request`. A server timeout or unreachable local LLM returns
`503 llm_unavailable`. If no valid tool call is returned after one retry, the
endpoint returns `502 invalid_tool_call`. Error responses use the standard
error envelope and never contain a stack trace.

## `POST /moderation/check` — compare spam filters

Runs both the specialist classifier and the structured-output LLM filter on
the submitted 1–500 character text. Empty and whitespace-only text are
rejected with `422 invalid_request`. This endpoint saves nothing. Each result
includes `is_spam` (or `null` if that filter failed) and `latency_ms`; the
specialist may include `confidence`, and the LLM result includes `category` and
`reason`. The failed filter has `error: "filter_unavailable"` while the other
result is still returned.

```json
{"text": "Buy followers now"}
```

```json
{
  "classifier": {
    "verdict": {"is_spam": true, "confidence": 0.98},
    "latency_ms": 37.2,
    "error": null
  },
  "llm": {
    "verdict": {
      "is_spam": true,
      "category": "promotion",
      "reason": "It advertises a paid service."
    },
    "latency_ms": 1820.5,
    "error": null
  }
}
```

Both endpoints use the environment configuration documented in the
[project README](../README.md#week-9--local-rewrites-and-spam-moderation).

### Out of scope for this contract

Listing or deleting posts, user authentication, feeds and ranking.