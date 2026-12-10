"""Command line for the free analyst, so you can test without Slack.

  python -m analyst ask "What is our win rate?"                  # route + answer (DuckDB)
  python -m analyst ask "Why are we losing deals to Rivalis?" --target snowflake
  python -m analyst search "pilot objections in the West" --no-llm # call-note search only, no LLM call
  python -m analyst context --profile ossie                       # print the prompt the model gets
"""

from __future__ import annotations

import argparse
import sys

from .env import load_dotenv


def main(argv=None):
    load_dotenv()
    p = argparse.ArgumentParser(prog="python -m analyst", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("ask", "search"):
        s = sub.add_parser(name)
        s.add_argument("question")
        s.add_argument("--target", choices=["duckdb", "snowflake"], help="default: snowflake if .env has SNOWFLAKE_ACCOUNT, else duckdb")
        s.add_argument("--profile", default="tuned", choices=["ossie", "tuned"])
        s.add_argument("--no-llm", action="store_true", help="search only: skip the LLM summary")
    c = sub.add_parser("context")
    c.add_argument("--profile", default="tuned", choices=["ossie", "tuned"])
    c.add_argument("--dialect", default="duckdb", choices=["duckdb", "snowflake"])
    args = p.parse_args(argv)

    if args.cmd == "context":
        from .semantic_context import build_context

        print(build_context(args.profile, args.dialect))
        return

    from .warehouse import get_warehouse

    try:
        wh = get_warehouse(args.target)
    except (FileNotFoundError, RuntimeError) as e:
        sys.exit(f"{e}\n(Use --target snowflake or --target duckdb to choose.)")
    if args.cmd == "search" and args.no_llm:
        from .formatting import notes_answer_text
        from .note_search import NoteIndex

        found = NoteIndex.from_warehouse(wh).search(args.question)
        print(notes_answer_text("Closest call notes:", found))
        return

    from .llm import ChatLLM, LLMError
    from .service import AnalyticsService

    try:
        llm = ChatLLM.from_env()
    except LLMError as e:
        sys.exit(str(e))
    svc = AnalyticsService(llm, wh, profile=args.profile)
    q = f"notes: {args.question}" if args.cmd == "search" else args.question
    out = svc.ask(q)
    print(out["text"])
    print(f"\n[{out['route']} | model {llm.label} | {llm.usage.calls} call(s), "
          f"{llm.usage.prompt_tokens + llm.usage.completion_tokens} tokens]", file=sys.stderr)


if __name__ == "__main__":
    main()
