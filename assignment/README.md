# Assignment deliverables

## Week 3 — Semantic search

The lab deliverable is in [`lab-03-semantic-search/`](lab-03-semantic-search/).

1. Open `lab-03-semantic-search/starter.ipynb`.
2. Run every cell from top to bottom.
3. Confirm that the final `RESULTS` block is present.
4. Copy the `RESULTS` block into the classroom submission, if required.

## Week 4 — Build the feed

The MovieLens exercise is in
[`lab-04-build-the-feed/`](lab-04-build-the-feed/). Follow that README to
download the dataset in a browser, tune weights using validation data, run the
test split once, and complete the notebook's `RESULTS` block. Do not commit the
MovieLens data.

The InstaKill `GET /feed` implementation and API contract are in the project
README and `docs/api-contract.md`.

## Week 5 — Learn the scorer

The neural-network lab is in
[`lab-05-neural-networks/`](lab-05-neural-networks/). Complete the NumPy
backpropagation task, tune the network on validation data, run the held-out
test, and keep the exported `like_model.npz`. Do not commit the MovieLens
dataset.

## Week 6 — Dirty data pipeline

Run [`lab-06-data-cleaning/week06.ipynb`](lab-06-data-cleaning/week06.ipynb)
from top to bottom using the MovieLens `latest-small` files. Keep
`feature_table.parquet` for Week 7; it is not a submission and should not be
committed. Week 6 does not require InstaKill changes.

## Week 7 — Failure Atlas

The run-only model audit is in
[`lab-07-failure-atlas/`](lab-07-failure-atlas/). Provide the Week 5
`like_model.npz` and Week 6 `feature_table.parquet`, then run the notebook.
Keep MovieLens and the feature table out of Git.

## Week 9 — Two spam filters

Run [`lab-09-two-spam-filters/week09.ipynb`](lab-09-two-spam-filters/week09.ipynb)
to compare structured local-LLM output with the specialist classifier on the
same labelled posts. The InstaKill implementation adds local `/funnyfy`
suggestions, configurable spam flagging, and a side-effect-free comparison
endpoint; model-backed inference is not required by the test suite.
