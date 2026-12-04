# Week 7 Lab — Failure Atlas

This is a run-only notebook: there are no code tasks. It evaluates the exported
Week 5 NumPy model on the Week 6 feature table and shows where its rankings
succeed or fail.

## Files and runtime

Place these two files next to `week07.ipynb`:

- `feature_table.parquet` from Week 6;
- `like_model.npz` from Week 5.

The notebook runs on CPU and uses NumPy, pandas, and Matplotlib. In Colab, run
the upload cell to select both files. Locally, install those packages if
needed, put the files beside the notebook, and run every cell from top to
bottom.

## What it checks

- Scores each candidate with the saved Week 5 MLP parameters.
- Computes NDCG@10 for the same validation and test moments.
- Compares the network with the available feature-only baselines, with paired
  user-bootstrap intervals.
- Builds a four-panel validation Failure Atlas and runs the chart linter.
- Rechecks the validation slices on test and prints a `RESULTS` block.

The Week 6 table uses one liked item among 99 sampled negatives per moment.
These results are not directly comparable to Week 7's InstaKill replay, which
ranks the complete eligible feed.
