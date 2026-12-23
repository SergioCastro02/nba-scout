"""Command-line entrypoint: `nba-scout <command>`."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .config import get_settings


def _cmd_ingest(args: argparse.Namespace) -> None:
    from .ingest import ingest

    report = ingest(data_dir=Path(args.data_dir), reset=not args.no_reset)
    print(
        f"ingested {report.documents} documents -> {report.chunks} chunks "
        f"-> {report.stored} in the '{get_settings().vector_store}' store"
    )


def _cmd_ask(args: argparse.Namespace) -> None:
    from .retrieval import format_context, retrieve

    results = retrieve(args.question, top_k=args.top_k)
    print(format_context(results))


def _cmd_eval(args: argparse.Namespace) -> None:
    from .eval import DATASET, DATASET_PT, render_markdown, run_eval

    dataset = DATASET_PT if args.dataset == "pt" else DATASET
    cases = dataset[: args.limit] if args.limit else dataset
    judge = None
    if args.judge and not args.retrieval_only:
        from .llm import get_chat_model

        judge = get_chat_model()

    report = run_eval(
        cases,
        retrieval_only=args.retrieval_only,
        judge_llm=judge,
        pace_seconds=args.pace,
    )
    markdown = render_markdown(report)
    print(markdown)
    if args.report:
        Path(args.report).write_text(markdown, encoding="utf-8")
        print(f"written to {args.report}")


def _cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run("nba_scout.api.app:app", host=args.host, port=args.port, reload=args.reload)


def _cmd_chat(args: argparse.Namespace) -> None:
    from .agents import answer_question
    from .telemetry import setup_telemetry

    setup_telemetry()
    state = answer_question(args.question)
    print(f"route: {', '.join(state.get('route', []))}\n")
    print(state["answer"])
    sources = {r.chunk.citation() for r in state.get("retrieved", [])}
    if sources:
        print("\nknowledge-base sources:")
        for s in sorted(sources):
            print(f"  - {s}")


def _force_utf8_output() -> None:
    """Make printing player names (e.g. Dončić) safe when stdout is a Windows cp1252 pipe."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main() -> None:
    _force_utf8_output()
    parser = argparse.ArgumentParser(prog="nba-scout", description=f"nba-scout {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="build the knowledge base", parents=[common])
    p_ingest.add_argument("--data-dir", default="data", help="dir with downloaded PDFs (optional)")
    p_ingest.add_argument("--no-reset", action="store_true", help="keep existing rows")
    p_ingest.set_defaults(func=_cmd_ingest)

    p_ask = sub.add_parser(
        "ask", help="retrieve passages for a question (no LLM yet)", parents=[common]
    )
    p_ask.add_argument("question")
    p_ask.add_argument("--top-k", type=int, default=None)
    p_ask.set_defaults(func=_cmd_ask)

    p_chat = sub.add_parser(
        "chat",
        help="answer a question with the full agent graph (needs an LLM key)",
        parents=[common],
    )
    p_chat.add_argument("question")
    p_chat.set_defaults(func=_cmd_chat)

    p_eval = sub.add_parser("eval", help="run the evaluation harness", parents=[common])
    p_eval.add_argument(
        "--retrieval-only",
        action="store_true",
        help="only deterministic retrieval metrics (no LLM)",
    )
    p_eval.add_argument(
        "--judge", action="store_true", help="score faithfulness/correctness with an LLM judge"
    )
    p_eval.add_argument("--limit", type=int, default=0, help="run only the first N cases")
    p_eval.add_argument(
        "--dataset", choices=["en", "pt"], default="en", help="golden set language (default en)"
    )
    p_eval.add_argument(
        "--pace",
        type=float,
        default=0.0,
        help="seconds to wait between cases (use ~20 on Gemini's 15 req/min free tier)",
    )
    p_eval.add_argument("--report", help="also write the markdown report to this path")
    p_eval.set_defaults(func=_cmd_eval)

    p_serve = sub.add_parser("serve", help="run the HTTP API", parents=[common])
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--reload", action="store_true")
    p_serve.set_defaults(func=_cmd_serve)

    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        args.func(args)
    except Exception as e:  # noqa: BLE001
        from .retrieval import EmbeddingMismatchError

        if isinstance(e, EmbeddingMismatchError):
            raise SystemExit(f"error: {e}") from None
        raise


if __name__ == "__main__":
    main()
