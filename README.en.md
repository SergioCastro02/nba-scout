# nba-scout

> 🇧🇷 [Ler em português](README.md) · This is the English version.

[![CI](https://github.com/SergioCastro02/nba-scout/actions/workflows/ci.yml/badge.svg)](https://github.com/SergioCastro02/nba-scout/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A multi-agent NBA assistant. It answers questions by combining a **RAG knowledge
base** over the NBA rulebook and Collective Bargaining Agreement with **live
statistics tools**, orchestrated as a **LangGraph** agent graph.

```mermaid
flowchart TD
    Q["question"] --> R{"router<br/>(LLM, structured output)"}
    R -->|rules| A["rules agent<br/>RAG over rulebook + CBA<br/>(pgvector or in-memory)"]
    R -->|stats| B["stats agent<br/>ReAct over stats tools<br/>(nba-mcp-server or nba_api)"]
    A --> S["synthesis<br/>keeps the [n] citations"]
    B --> S
    S --> O["grounded answer + sources"]
```

The router can pick one specialist or both; when both run they run in parallel.

![nba-scout chat demo](docs/demo.gif)

Three real `nba-scout chat` runs on the Gemini free tier, 16-21 s each end to end (the answers are the captured output, see [`docs/demo_session.txt`](docs/demo_session.txt); only the typing and pauses in the GIF are replayed by [`scripts/render_demo.py`](scripts/render_demo.py)). One of them, in text:

```text
$ nba-scout chat "Is a flagrant 2 an automatic ejection, and who led the NBA in points per game in 2023-24?"

route: rules, stats

A Flagrant 2 foul results in an automatic ejection [1].

Regarding who led the NBA in points per game in 2023-24, Joel Embiid had the highest
average at 34.7 PPG, but Luka Doncic won the official scoring title by averaging
33.9 PPG across 70 games due to Embiid playing only 39 games (falling short of the
minimum game requirement).

knowledge-base sources:
  - NBA Rules (summary) / Flagrant fouls
  ...
```

> **Status:** RAG + LangGraph agents + FastAPI (streaming) + evaluation harness +
> OpenTelemetry + Docker/Terraform for AWS are in place and tested. The AWS stack is
> validated but has not been applied; there is no public demo yet. See the
> [Roadmap](#roadmap).

## Results

Measured on the golden set (13 cases) with the full 2023 CBA indexed
(701 documents, 2,264 chunks), local `bge-small-en-v1.5` embeddings, no LLM calls:

| Metric | Score | Command |
|---|---|---|
| Context recall | 1.000 | `nba-scout ingest && nba-scout eval --retrieval-only` |
| Reciprocal rank | 0.942 | same |
| Unit + integration tests | 53 passed | `pytest -q` |
| Lint | clean | `ruff check .` |

The LLM-judged metrics (route accuracy, faithfulness, correctness) and the
before/after story of the fixes they drove are in
[`docs/evaluation.md`](docs/evaluation.md).

## Design

| Concern | Choice | Why |
|---|---|---|
| Orchestration | LangGraph | explicit state machine with a conditional fan-out; each node is traceable |
| LLM | Bedrock / Anthropic / Google, config-selected | one interface (`llm.get_chat_model`); deploy on Bedrock, dev on Anthropic or a free Gemini key |
| Embeddings | fastembed (local ONNX) **or** Bedrock Titan | works offline out of the box; Titan for AWS |
| Vector store | pgvector **or** in-memory, config-selected | `VectorStore` Protocol — prod path is Postgres, tests/quickstart use numpy |
| Stats | [`nba-mcp-server`](https://github.com/SergioCastro02/nba-mcp-server) over MCP, or `nba_api` direct | the MCP server is a separate project; falls back to local tools if unreachable |

Provider and store are chosen by env vars (`NBA_SCOUT_*`), never by code changes —
the same container image runs locally and in AWS.

## Quickstart (no Docker, no API keys)

```bash
python -m venv .venv && . .venv/Scripts/activate
pip install -e ".[dev]"

nba-scout ingest -v                       # builds the in-memory KB from bundled summaries
nba-scout ask "how many fouls before a player fouls out?"
```

`ask` returns the raw retrieved passages. For a full answer through the agent
graph, set an LLM key and use `chat`:

```bash
# Google AI Studio gives a free API key with no credit card: https://aistudio.google.com/apikey
export NBA_SCOUT_LLM_PROVIDER=google
export NBA_SCOUT_GOOGLE_API_KEY=AIza...

nba-scout chat "is a flagrant 2 an automatic ejection, and who led the league in points in 2023-24?"
```

(Or `NBA_SCOUT_LLM_PROVIDER=anthropic` / `bedrock` with the matching credentials.)

The router sends the rules half to the RAG agent and the stats half to a ReAct
agent over the live-stats tools; the synthesis node merges them, keeping the
knowledge-base citations.

> One question makes ~3–5 LLM calls (router + each specialist + synthesis). On
> Gemini's free tier use a `*-flash-lite` model — the full `flash` models have a
> low daily request quota.

## HTTP API

```bash
nba-scout serve                 # http://127.0.0.1:8000  (docs at /docs)
```

| Endpoint | Purpose |
|---|---|
| `GET /healthz` | liveness + effective config (providers, store, KB size) |
| `POST /ask` | `{question}` → `{answer, route, sources}` |
| `POST /ask/stream` | Server-Sent Events: one `step` event per graph node, then a final `answer` event |
| `GET /docs` | OpenAPI UI |

```bash
curl -N -X POST localhost:8000/ask/stream \
  -H 'content-type: application/json' \
  -d '{"question":"is a flagrant 2 an ejection, and who led the league in blocks in 2023-24?"}'
```

```
event: step
data: {"node": "router", "keys": ["route"]}

event: step
data: {"node": "rules", "keys": ["retrieved", "rules_findings"]}

event: step
data: {"node": "stats", "keys": ["stats_findings"]}

event: step
data: {"node": "synthesis", "keys": ["answer"]}

event: answer
data: {"question": "...", "route": ["rules","stats"], "answer": "...", "sources": [...]}
```

Every response carries an `x-request-id` header and each request is logged as one
JSON line with method, path, status and latency.

### Tracing

**LangSmith** (LLM-level traces: prompts, tokens, latency per call). Set these and
every graph run is captured:

```bash
export LANGSMITH_TRACING=true
export LANGSMITH_API_KEY=lsv2_...
```

**OpenTelemetry** (service-level traces, vendor-neutral). Install the extra and point
it at any OTLP/HTTP collector (Jaeger, Grafana Tempo, Datadog, AWS X-Ray via the
ADOT collector...):

```bash
pip install -e ".[otel]"
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
nba-scout serve
```

Each request becomes a trace: the FastAPI span with one child span per graph node
(`node.router`, `node.rules`, `node.stats`, `node.synthesis`), carrying the routing
decision, retrieved-chunk count and answer length. For a quick look without a
collector, use `NBA_SCOUT_OTEL_CONSOLE=true`. With the extra missing or tracing off,
the code paths are no-ops.

```bash
# local viewer
docker run --rm -p 16686:16686 -p 4318:4318 jaegertracing/all-in-one
# then open http://localhost:16686
```

## With Postgres + pgvector (Docker)

The full stack — Postgres, a one-shot ingest, and the API:

```bash
export NBA_SCOUT_GOOGLE_API_KEY=AIza...       # or NBA_SCOUT_ANTHROPIC_API_KEY
docker compose up --build
# API on http://localhost:8000 once the ingest job finishes
```

Or just the database, with the app running on the host:

```bash
docker compose up -d db
export NBA_SCOUT_VECTOR_STORE=pgvector
nba-scout ingest -v && nba-scout serve
```

## Real documents

The bundled corpus is short original summaries so the project runs immediately.
To also index the full 2023 CBA (about 2,260 chunks):

```bash
python scripts/download_corpus.py        # downloads the CBA PDF into data/
nba-scout ingest --data-dir data -v      # ~10 minutes on CPU with the local embedder
```

The NBA rulebook has no stable PDF URL: download it manually from
https://official.nba.com/rulebook/, save it as `data/NBA Official Rulebook.pdf`, and
ingest again. `data/` is gitignored; the documents are not redistributed.
Results with the full CBA indexed are in [`docs/evaluation.md`](docs/evaluation.md).

## Configuration

See [`.env.example`](.env.example). Key vars:

| Var | Default | Notes |
|---|---|---|
| `NBA_SCOUT_LLM_PROVIDER` | `anthropic` | or `bedrock`, or `google` (free tier) |
| `NBA_SCOUT_EMBEDDING_PROVIDER` | `fastembed` | or `bedrock` (set `EMBEDDING_DIM=1024`) |
| `NBA_SCOUT_FASTEMBED_MODEL` | `BAAI/bge-small-en-v1.5` | use `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` for Portuguese; re-run `ingest` after changing |
| `NBA_SCOUT_VECTOR_STORE` | `memory` | or `pgvector` |
| `NBA_SCOUT_MCP_SERVER_URL` | _unset_ | e.g. `http://localhost:8000/mcp` — the stats agent uses [nba-mcp-server](https://github.com/SergioCastro02/nba-mcp-server)'s tools; unreachable → falls back to local `nba_api` |

## Evaluation

```bash
nba-scout eval --retrieval-only     # deterministic retrieval metrics, no API cost
nba-scout eval --judge              # + faithfulness / correctness via an LLM judge
```

Scores a golden set on context recall, reciprocal rank, route accuracy,
faithfulness and answer correctness. See [`docs/evaluation.md`](docs/evaluation.md).

## Deploy to AWS

Terraform stack in [`infra/`](infra/README.md): ECS Fargate service + RDS Postgres
(pgvector) + ALB + CloudWatch. LLM and embeddings on Bedrock via the task IAM role
(no stored keys); database URL in Secrets Manager; a separate ECS task for
ingestion. `terraform validate` and `docker build` run in CI.

## Development

```bash
ruff check .
pytest
```

## Roadmap

- [x] Config-driven providers (LLM / embeddings / vector store)
- [x] Ingestion pipeline (bundled summaries + PDF loader) and retrieval
- [x] LangGraph agent graph: router → rules / stats → synthesis
- [x] FastAPI service: `/ask`, SSE `/ask/stream`, `/healthz`, `/readyz`, request logging
- [x] LangSmith tracing (env-driven)
- [x] Evaluation harness: retrieval + route + faithfulness + correctness
- [x] Docker image + Terraform (ECS Fargate, RDS Postgres, Bedrock)
- [x] Stats agent talks to `nba-mcp-server` over MCP when `NBA_SCOUT_MCP_SERVER_URL` is set (falls back to local `nba_api` tools if unreachable)
- [x] OpenTelemetry traces (OTLP export; metrics still to do)
- [x] Multilingual embeddings: measured and documented (opt-in via `NBA_SCOUT_FASTEMBED_MODEL`, see [`docs/evaluation.md`](docs/evaluation.md)); the KB now rejects a mismatched embedding model
- [x] Continuous deploy workflow (GitHub OIDC → ECR → ECS, manual trigger; needs an `apply` first)

## License

MIT
