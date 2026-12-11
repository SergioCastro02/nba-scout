# Evaluation

`nba-scout eval` runs a golden set (`src/nba_scout/eval/dataset.py`) through the
pipeline and scores it. Retrieval metrics are deterministic; quality metrics use
an LLM as judge.

## Metrics

| Metric | LLM? | What it measures |
|---|---|---|
| **context recall** | no | fraction of the KB sections a correct answer needs that were retrieved (top-k) |
| **reciprocal rank** | no | 1/rank of the first correct section — rewards putting the right passage first |
| **route accuracy** | router only | did the router pick exactly the expected specialist(s)? |
| **faithfulness** | yes (judge) | are the answer's claims supported by the retrieved context? (0–1) |
| **correctness** | yes (judge) | fraction of the case's expected facts the answer states (0–1) |

Each golden case pins the expected route, the required KB sections, and the facts
the answer must contain.

## Running it

```bash
nba-scout ingest

# deterministic, no API cost — safe for CI
nba-scout eval --retrieval-only

# full: runs the graph + LLM judge (needs NBA_SCOUT_*_API_KEY)
# --pace keeps you under per-minute quotas (Gemini free tier is 15 req/min)
nba-scout eval --judge --pace 20 --report docs/eval_sample_run.md

# quick subset
nba-scout eval --judge --limit 4
```

A failed case (transient provider error, etc.) is recorded in an **errors**
section instead of aborting the run. Transient 429/503s are retried, waiting the
delay the provider reports (`retryDelay`), capped at 60s.

## Caveats

- The bundled corpus is short original summaries, so retrieval scores are high.
  The harness earns its keep as the corpus grows to the full rulebook + CBA
  (`scripts/download_corpus.py`) and as a **regression gate** — run it before and
  after a change to chunking, the embedding model, or a prompt.
- Judge scores vary run to run (LLM non-determinism) and depend on the judge
  model. Treat them as a trend, not an absolute.
- Judge and generator use the same configured provider here; for a stricter
  setup, point the judge at a different/stronger model.

## Sample run

[`eval_sample_run.md`](eval_sample_run.md) is the committed `--judge` run. How it got
there:

1. The first baseline (context recall 0.85, route accuracy 0.92, correctness 0.96)
   exposed two real problems:
   - `rules-play-in`: the router sent "which seeds play in the play-in tournament?"
     to `stats` (the word "seeds"), so the knowledge base was never queried.
   - `stats-scoring-leader-2023-24`: the answer named one scoring leader without
     separating the highest average (Embiid, 39 games) from the official title
     (Doncic).
2. Fixes: the router prompt now decides by what is asked rather than keywords, with
   examples; `stat_leaders` returns games played and the stats prompt asks for the
   average-vs-title distinction.
3. A later run showed `faithfulness = 0.00` on one case. Re-running that case gave 1.0:
   the judge had returned an unparseable reply, which the code recorded as a real 0.
   The judge now retries once and, if it still fails, leaves the case unscored and
   says so.
4. Current run: every metric 1.0.

**Read that last number with care.** The golden set is 13 cases written by the same
person who wrote the 25-chunk corpus, and the router fix was made after seeing the
failing case, so this is no longer an independent test of it. A perfect score on a
saturated set says the regressions are covered, not that the system is perfect.
The next step is a harder corpus (the full CBA PDF) and more cases written blind.
