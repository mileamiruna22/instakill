# Week 4 Lab - Build the Feed

This CPU-only lab explores a small feed ranker built from freshness, user affinity, and popularity signals. The notebook implements the ranker and tests; the task is to tune the signal weights and complete the `RESULTS` block at the end of `week04.ipynb`.

## Run the notebook

1. Use Python 3.11 or newer and open `week04.ipynb` in Jupyter or VS Code.
2. Download the MovieLens `latest-small` zip in a browser: <https://files.grouplens.org/datasets/movielens/ml-latest-small.zip>.
3. Extract the archive next to the notebook so `ml-latest-small/ratings.csv` exists. The notebook also supports uploading the zip in Colab.
4. Run all cells from top to bottom. NumPy is the only third-party dependency; the rest uses the Python standard library.
5. Tune the weights using the validation split. Once they beat the default and both baselines, run the held-out test cell. Do not tune against test results; if the check fails, return to validation as directed in the notebook.
6. Review the saved `RESULTS` block and outputs before submitting.

The notebook uses MovieLens ratings of 4 or higher as likes. Its results are specific to the fixed split and machine used for the timing measurements.

## Data and compute policy

The dataset is public and is not included in this repository. Do not commit the downloaded zip or extracted CSV files. The notebook runs on CPU and does not use a vector database, hosted inference, a paid API, `sklearn`, or a recommender-system framework.
