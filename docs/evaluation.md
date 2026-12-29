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

## Against the full CBA

The same golden set, re-run after indexing the full 2023 CBA PDF alongside the
summaries (2264 chunks instead of 25): [`eval_full_corpus.md`](eval_full_corpus.md).

| | summaries only | + full CBA |
|---|---|---|
| context recall | 1.00 | 1.00 |
| reciprocal rank | 1.00 | 0.94 |
| faithfulness | 1.00 | 1.00 |
| correctness | 1.00 | 1.00 |

The one change is `cba-second-apron` (RR 0.25): three pages of the real CBA about
second-apron restrictions now outrank the summary section, with near-identical
similarity (0.818 vs 0.813). Those pages answer the question as well as the summary
does, so this is a limit of the metric, which only credits the section name written
into the golden case, not a retrieval failure. A better metric would accept any
retrieved passage containing the required facts.

What the run does show: with 90x more text and legal wording, the router still picks
the right specialists and the answers stay grounded. It does not show anything about
the rulebook, which is not indexed (no stable PDF URL; see the README).

## Portuguese queries and the embedding model

The default embedder (`bge-small-en`) is English-only. `nba-scout eval --dataset pt`
runs Portuguese versions of the retrieval cases (same required KB sections), so the
embedding models can be compared directly. Summaries-only corpus, retrieval only:

| embedding model | EN recall / RR | PT recall / RR |
|---|---|---|
| `BAAI/bge-small-en-v1.5` (default) | 1.00 / 1.00 | 0.80 / 0.53 |
| `paraphrase-multilingual-MiniLM-L12-v2` | 1.00 / 0.94 | 1.00 / 0.93 |

The multilingual model fixes Portuguese (recall 0.80 to 1.00, RR 0.53 to 0.93) for a
small English cost (RR 1.00 to 0.94). It is not the default because the demo and
golden set are English. To use it:

```bash
export NBA_SCOUT_FASTEMBED_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
nba-scout ingest        # required: the vector space differs even though both are 384-d
```

Caveats: 10 cases, a 25-chunk corpus, and one run each; the PT questions were
translated by hand. The comparison was not repeated on the full CBA.

### A guard against a silent failure

Both models are 384-dimensional, so switching the model without re-indexing raises no
error and returns meaningless passages. The knowledge base now records the embedding
model that built it, and retrieval raises `EmbeddingMismatchError` (and `/readyz`
returns 503) if the active model differs. A KB built before this check existed has no
recorded model and is let through.
