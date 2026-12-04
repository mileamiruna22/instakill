# Offline feed evaluation protocol

## Question

The evaluation asks whether each feed strategy ranks posts that a user will
like in the next time period among the user's top 10, and whether the Week 5
learned scorer improves on the strongest non-learned baseline. This is an
offline replay, not an API endpoint or a change to feed ranking.

## Cut-off and snapshot

By default, the cut-off `T` is one second after the event at the 80th percentile
of the database's likes; adding one second keeps events sharing the percentile
timestamp on the past side. `--cutoff` accepts an ISO date or datetime and
overrides that rule. The evaluator backs up the source database to a temporary
SQLite file, removes posts and likes at or after `T`, and rebuilds follows from
the remaining likes. It also removes users created at or after `T`, along with
their posts and likes, so the snapshot contains no future-created accounts.
The source database is opened read-only and is never modified. All database
timestamps are interpreted as UTC.

## Users

A user is included when they have at least three likes before `T` and at least
one like at or after `T` on a post created before `T`. There is one evaluation
question per included user. User activity groups are based only on their
pre-cut-off like count: `new (<10 likes)`, `casual (10-49)`,
`regular (50-199)`, and `power (200+)`.

## Candidates

`chronological`, `for_you`, and `learned` are requested from the same
`FeedService.get_feed` function used by `GET /feed`, with the snapshot
repository, `now=T`, and `limit=10`. The `popularity` baseline is an
evaluation-only scorer: it ranks the same eligible candidate posts from the
feed repository by their pre-cut-off like counts, descending, then `post_id`
ascending. It is not added to the API.

## Relevance

Relevant posts are snapshot posts that the user liked at or after `T`. Likes
of posts created at or after `T` are excluded because those posts could not
have appeared in the snapshot. Each relevant post receives binary relevance
1; all other returned posts receive 0.

## Metric

The per-user metric is NDCG@10. For the returned ranking,
`DCG = sum(rel_i / log2(i + 2))` for positions `i=0..9`. The ideal DCG places
all relevant posts first, up to 10. NDCG is DCG divided by ideal DCG and is 0
when the feed returns no relevant post.

## Intervals and comparisons

The script reports percentile 95% bootstrap intervals over users, using 10,000
resamples and the requested fixed seed. The same sampled users are used for all
strategies and for paired differences. In each population, the best baseline
is selected by its observed mean among `chronological`, `popularity`, and
`for_you`; `learned` is compared with that fixed baseline. The verdict is
`wins` when the entire interval is above zero, `loses` when it is below zero,
and `unclear` otherwise.

## Slices

Results are reported for the four user activity groups above and for an
additional content-age slice. The latter classifies each user by the median
age, at `T`, of their relevant posts: `fresh-interest (<1 year)` or
`older-interest (>=1 year)`. This is a user-level proxy for the age of content
they value; it is not a claim that the full candidate feed contains only fresh
posts.

## Known limitations

The Week 5 model was trained using likes before the 70th-percentile time
boundary of the same MovieLens history. The report counts evaluation likes
that also fall before that boundary; any such overlap can make `learned` look
better than it would on unseen labels. With the default 80th-percentile
cut-off, no evaluation likes should overlap the training period, but using the
same underlying MovieLens population and selecting the model on validation
data still limits independence.

MovieLens is a movie catalogue with ratings collected over many years, not a
social network with a stream of newly created posts. The fresh-interest slice
shows which strategy works better for users whose later-liked posts are recent,
but it cannot establish which strategy wins on an actual feed of new social
posts. Read that slice together with the content-age distribution and the
overall result.

## Reproduction and metadata

`scripts/seed_movielens.py` creates the deterministic evaluation database from
the uncommitted `ml-latest-small` files. The report records a canonical
row-based SHA-256 fingerprint of the database and the last Git commit that
changed `scripts/evaluate.py`. Using the evaluator's source commit, rather than
the report commit that contains the generated table, avoids a self-referential
Git hash and lets a fresh clone reproduce `baseline_table.md` byte-for-byte.
The evaluation database and MovieLens source files are not committed.
