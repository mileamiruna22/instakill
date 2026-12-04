# Lab 03 - Semantic Search

This lab uses a compact pretrained Sentence Transformers encoder to search a
deterministic synthetic corpus. Embedding and retrieval run on CPU; NumPy
implements cosine similarity and top-*k* ranking.

## Setup

From the repository root:

```bash
python -m pip install -e ".[dev]"
python -m pip install jupyter
python -m jupyter notebook assignment/lab-03-semantic-search/starter.ipynb
```

The first run downloads `all-MiniLM-L6-v2`, a compact model. Internet access
is required for that initial download. After the model is cached, embedding
still runs locally on CPU.

## Run

1. Choose `Kernel > Restart & Run All`.
2. Confirm that all acceptance assertions pass.
3. Copy the final JSON printed under `RESULTS`.

The notebook:

- generates exactly 1,200 short synthetic posts;
- creates normalized embeddings with `all-MiniLM-L6-v2`;
- computes cosine similarity itself with NumPy;
- applies deterministic descending-score and ascending-`post_id` ordering;
- uses no vector database, hosted inference API, `sklearn`, or search framework.
