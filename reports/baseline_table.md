# Offline feed evaluation

NDCG@10 means are over users; intervals are paired 95% user bootstrap percentile intervals (10,000 resamples).

## Overall strategy scores

| Strategy | Mean NDCG@10 [95% CI] | Users |
|---|---:|---:|
| chronological | 0.0000 [0.0000, 0.0000] | 25 |
| popularity | 0.1098 [0.0335, 0.2032] | 25 |
| for_you | 0.0476 [0.0135, 0.0891] | 25 |
| learned | 0.1782 [0.0870, 0.2810] | 25 |

## Learned minus the best baseline

The best baseline is selected by the highest mean in each population; the paired bootstrap compares learned against that fixed baseline.

| Population slice | Best baseline | Difference [95% CI] | Users | Verdict |
|---|---|---:|---:|---|
| Overall | popularity | 0.0684 [-0.0078, 0.1549] | 25 | unclear |
| new (<10 likes) | popularity | -0.0304 [-0.3926, 0.3317] | 2 | unclear |
| casual (10-49) | popularity | 0.1053 [0.0017, 0.2275] | 9 | wins |
| regular (50-199) | popularity | -0.0004 [-0.0348, 0.0336] | 7 | unclear |
| power (200+) | popularity | 0.1179 [-0.0011, 0.3239] | 7 | unclear |
| fresh-interest (<1 year) | chronological | 0.0000 [0.0000, 0.0000] | 1 | unclear |
| older-interest (>=1 year) | popularity | 0.0712 [-0.0095, 0.1614] | 24 | unclear |

## Run metadata

- Cut-off (UTC, exclusive snapshot boundary): `2016-02-04T21:34:51Z`
- Seed: `42`
- Evaluated users: `25`
- Evaluation likes: `469`
- Evaluation likes inside the Week 5 model-training period: `0/469`
- Week 5 model-training boundary (70th percentile, exclusive): `2013-03-19T09:55:48Z`
- Database fingerprint (canonical row SHA-256): `a5630505344bc4312eb13ee3c07985c21f71112a7684de8feae4e7a887fb2a33`
- Evaluator git commit: `0763ae198495550f42e4d1d7b32e65a6486fcfbd`

The Week 5 model was trained using likes before its 70th-percentile time boundary. Evaluation likes overlapping that interval are counted above; such overlap can make learned results optimistic.
