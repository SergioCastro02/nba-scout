# nba-scout

> 🇺🇸 [Read in English](README.en.md) · Esta é a versão em português.

[![CI](https://github.com/SergioCastro02/nba-scout/actions/workflows/ci.yml/badge.svg)](https://github.com/SergioCastro02/nba-scout/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Um assistente de NBA com vários agentes. Ele responde perguntas juntando uma
**base de conhecimento com RAG** (busca nos documentos) sobre o livro de regras da
NBA e o Acordo Coletivo de Trabalho (CBA) com **ferramentas de estatísticas ao
vivo**, tudo orquestrado como um grafo de agentes em **LangGraph**.

```mermaid
flowchart TD
    Q["pergunta"] --> R{"roteador<br/>(LLM, saída estruturada)"}
    R -->|regras| A["agente de regras<br/>RAG sobre regras + CBA<br/>(pgvector ou em memória)"]
    R -->|estatísticas| B["agente de estatísticas<br/>ReAct sobre ferramentas de stats<br/>(nba-mcp-server ou nba_api)"]
    A --> S["síntese<br/>mantém as citações [n]"]
    B --> S
    S --> O["resposta fundamentada + fontes"]
```

O roteador pode escolher um especialista ou os dois; quando os dois rodam, rodam em paralelo.

![demo do chat do nba-scout](docs/demo.gif)

Três execuções reais de `nba-scout chat` no plano gratuito do Gemini, de 16 a 21 s cada, de ponta a ponta. As respostas são a saída capturada (veja [`docs/demo_session.txt`](docs/demo_session.txt)); só a digitação e as pausas do GIF são reproduzidas pelo [`scripts/render_demo.py`](scripts/render_demo.py). Perguntas e respostas da demo estão em inglês. Uma delas, em texto:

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

> **Status:** RAG + agentes LangGraph + FastAPI (com streaming) + avaliação +
> OpenTelemetry + Docker/Terraform para AWS estão prontos e testados. A stack da AWS
> foi validada, mas nunca foi aplicada; ainda não há demo pública. Veja o
> [Roteiro](#roteiro).

## Resultados

Medidos no conjunto de referência (13 casos) com o CBA de 2023 completo indexado
(701 documentos, 2.264 trechos), embeddings locais `bge-small-en-v1.5`, sem chamadas a LLM:

| Métrica | Valor | Comando |
|---|---|---|
| Recall de contexto (o trecho certo veio na busca) | 1,000 | `nba-scout ingest && nba-scout eval --retrieval-only` |
| Rank recíproco (em que posição o trecho certo apareceu) | 0,942 | o mesmo |
| Testes unitários e de integração | 53 passaram | `pytest -q` |
| Lint | limpo | `ruff check .` |

As métricas avaliadas por um LLM juiz (acerto da rota, fidelidade às fontes,
correção) e a história do antes e depois das correções que elas motivaram estão em
[`docs/evaluation.md`](docs/evaluation.md).

## Decisões de projeto

| Tema | Escolha | Por quê |
|---|---|---|
| Orquestração | LangGraph | máquina de estados explícita, com bifurcação condicional; cada nó é rastreável |
| LLM | Bedrock / Anthropic / Google, escolhido por configuração | uma só interface (`llm.get_chat_model`); em produção Bedrock, em desenvolvimento Anthropic ou uma chave gratuita do Gemini |
| Embeddings | fastembed (ONNX local) **ou** Bedrock Titan | funciona offline de cara; Titan para a AWS |
| Banco vetorial | pgvector **ou** em memória, escolhido por configuração | protocolo `VectorStore`: o caminho de produção é Postgres, testes e início rápido usam numpy |
| Estatísticas | [`nba-mcp-server`](https://github.com/SergioCastro02/nba-mcp-server) via MCP, ou `nba_api` direto | o servidor MCP é outro projeto; se não responder, cai nas ferramentas locais |

Provedor e banco vetorial são escolhidos por variáveis de ambiente (`NBA_SCOUT_*`),
nunca por mudança de código: a mesma imagem de contêiner roda localmente e na AWS.

## Início rápido (sem Docker e sem chave de API)

```bash
python -m venv .venv && . .venv/Scripts/activate
pip install -e ".[dev]"

nba-scout ingest -v                       # monta a base em memória a partir dos resumos incluídos
nba-scout ask "how many fouls before a player fouls out?"
```

O `ask` devolve os trechos recuperados, sem montar uma resposta. Para uma resposta
completa pelo grafo de agentes, configure uma chave de LLM e use o `chat`:

```bash
# O Google AI Studio dá uma chave gratuita, sem cartão de crédito: https://aistudio.google.com/apikey
export NBA_SCOUT_LLM_PROVIDER=google
export NBA_SCOUT_GOOGLE_API_KEY=AIza...

nba-scout chat "is a flagrant 2 an automatic ejection, and who led the league in points in 2023-24?"
```

(Ou use `NBA_SCOUT_LLM_PROVIDER=anthropic` / `bedrock` com as credenciais correspondentes.)

O roteador manda a parte de regras para o agente RAG e a parte de estatísticas para
um agente ReAct sobre as ferramentas de estatísticas ao vivo; o nó de síntese junta
as duas, mantendo as citações da base de conhecimento.

> Cada pergunta faz de 3 a 5 chamadas ao LLM (roteador + cada especialista + síntese).
> No plano gratuito do Gemini, use um modelo `*-flash-lite`: os modelos `flash`
> completos têm uma cota diária de requisições baixa.

## API HTTP

```bash
nba-scout serve                 # http://127.0.0.1:8000  (documentação em /docs)
```

| Endpoint | Para quê |
|---|---|
| `GET /healthz` | está vivo + configuração efetiva (provedores, banco, tamanho da base) |
| `POST /ask` | `{question}` → `{answer, route, sources}` |
| `POST /ask/stream` | Server-Sent Events: um evento `step` por nó do grafo e, no fim, um evento `answer` |
| `GET /docs` | interface OpenAPI |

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

Toda resposta traz um cabeçalho `x-request-id`, e cada requisição vira uma linha de
log em JSON com método, caminho, status e latência.

### Rastreamento

**LangSmith** (rastros no nível do LLM: prompts, tokens, latência por chamada).
Defina estas variáveis e toda execução do grafo é registrada:

```bash
export LANGSMITH_TRACING=true
export LANGSMITH_API_KEY=lsv2_...
```

**OpenTelemetry** (rastros no nível do serviço, sem amarrar a um fornecedor). Instale
o extra e aponte para qualquer coletor OTLP/HTTP (Jaeger, Grafana Tempo, Datadog,
AWS X-Ray via coletor ADOT...):

```bash
pip install -e ".[otel]"
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
nba-scout serve
```

Cada requisição vira um rastro: o span do FastAPI com um span filho por nó do grafo
(`node.router`, `node.rules`, `node.stats`, `node.synthesis`), carregando a decisão
de roteamento, a quantidade de trechos recuperados e o tamanho da resposta. Para uma
olhada rápida sem coletor, use `NBA_SCOUT_OTEL_CONSOLE=true`. Sem o extra instalado
ou com o rastreamento desligado, esses trechos de código não fazem nada.

```bash
# visualizador local
docker run --rm -p 16686:16686 -p 4318:4318 jaegertracing/all-in-one
# depois abra http://localhost:16686
```

## Com Postgres + pgvector (Docker)

A stack completa: Postgres, uma ingestão única e a API:

```bash
export NBA_SCOUT_GOOGLE_API_KEY=AIza...       # ou NBA_SCOUT_ANTHROPIC_API_KEY
docker compose up --build
# a API sobe em http://localhost:8000 quando a ingestão terminar
```

Ou só o banco, com a aplicação rodando na sua máquina:

```bash
docker compose up -d db
export NBA_SCOUT_VECTOR_STORE=pgvector
nba-scout ingest -v && nba-scout serve
```

## Documentos reais

O material incluído são resumos curtos e originais, para o projeto rodar na hora.
Para indexar também o CBA de 2023 completo (cerca de 2.260 trechos):

```bash
python scripts/download_corpus.py        # baixa o PDF do CBA para data/
nba-scout ingest --data-dir data -v      # ~10 minutos em CPU com o embedder local
```

O livro de regras da NBA não tem uma URL estável de PDF: baixe manualmente em
https://official.nba.com/rulebook/, salve como `data/NBA Official Rulebook.pdf` e
rode a ingestão de novo. A pasta `data/` está no `.gitignore`; os documentos não são
redistribuídos. Os resultados com o CBA completo indexado estão em
[`docs/evaluation.md`](docs/evaluation.md).

## Configuração

Veja o [`.env.example`](.env.example). Variáveis principais:

| Variável | Padrão | Observações |
|---|---|---|
| `NBA_SCOUT_LLM_PROVIDER` | `anthropic` | ou `bedrock`, ou `google` (plano gratuito) |
| `NBA_SCOUT_EMBEDDING_PROVIDER` | `fastembed` | ou `bedrock` (defina `EMBEDDING_DIM=1024`) |
| `NBA_SCOUT_FASTEMBED_MODEL` | `BAAI/bge-small-en-v1.5` | use `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` para português; rode a `ingest` de novo depois de trocar |
| `NBA_SCOUT_VECTOR_STORE` | `memory` | ou `pgvector` |
| `NBA_SCOUT_MCP_SERVER_URL` | _não definida_ | por exemplo `http://localhost:8000/mcp`: o agente de estatísticas usa as ferramentas do [nba-mcp-server](https://github.com/SergioCastro02/nba-mcp-server); se não responder, cai no `nba_api` local |

## Avaliação

```bash
nba-scout eval --retrieval-only     # métricas de busca determinísticas, sem custo de API
nba-scout eval --judge              # + fidelidade e correção por um LLM juiz
```

Pontua um conjunto de referência em recall de contexto, rank recíproco, acerto da
rota, fidelidade e correção da resposta. Veja [`docs/evaluation.md`](docs/evaluation.md).

## Deploy na AWS

Stack em Terraform em [`infra/`](infra/README.md): serviço ECS Fargate + RDS Postgres
(pgvector) + ALB + CloudWatch. LLM e embeddings no Bedrock pelo papel IAM da tarefa
(sem chaves guardadas); URL do banco no Secrets Manager; uma tarefa ECS separada para
a ingestão. `terraform validate` e `docker build` rodam no CI.

## Desenvolvimento

```bash
ruff check .
pytest
```

## Roteiro

- [x] Provedores guiados por configuração (LLM / embeddings / banco vetorial)
- [x] Pipeline de ingestão (resumos incluídos + leitor de PDF) e busca
- [x] Grafo de agentes em LangGraph: roteador → regras / estatísticas → síntese
- [x] Serviço FastAPI: `/ask`, SSE `/ask/stream`, `/healthz`, `/readyz`, log de requisições
- [x] Rastreamento com LangSmith (por variáveis de ambiente)
- [x] Harness de avaliação: busca + rota + fidelidade + correção
- [x] Imagem Docker + Terraform (ECS Fargate, RDS Postgres, Bedrock)
- [x] O agente de estatísticas fala com o `nba-mcp-server` via MCP quando `NBA_SCOUT_MCP_SERVER_URL` está definida (cai nas ferramentas locais do `nba_api` se não responder)
- [x] Rastros com OpenTelemetry (exportação OTLP; métricas ainda por fazer)
- [x] Embeddings multilíngues: medidos e documentados (opcionais via `NBA_SCOUT_FASTEMBED_MODEL`, veja [`docs/evaluation.md`](docs/evaluation.md)); a base agora recusa um modelo de embedding diferente do usado na ingestão
- [x] Workflow de deploy contínuo (GitHub OIDC → ECR → ECS, disparo manual; precisa de um `apply` antes)

## Licença

MIT
