"""Slack bot: mention it in a channel or DM it, and it answers from the sales data.

Runs on your laptop in Socket Mode, so there is no server to host and no public URL.
Numbers questions go to the free LLM analyst (text-to-SQL over the semantic layer);
"why / what did they say" questions go to call-note search. Every reply shows its
evidence: the SQL that ran, or the note ids it used.

  make bot                    # Snowflake if .env has SNOWFLAKE_ACCOUNT, else local DuckDB
  make bot TARGET=duckdb      # force local

Needs in .env: SLACK_BOT_TOKEN (xoxb-...), SLACK_APP_TOKEN (xapp-..., connections:write),
plus the LLM settings (see analyst/llm.py). Set the app up from bot/manifest.yml.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyst.env import load_dotenv  # noqa: E402

MENTION = re.compile(r"<@[A-Z0-9]+>\s*")
HELP = (
    "Ask me about sales: pipeline, win rates, lead conversion, new logos, or what customers said on calls.\n"
    "• _What is our win rate by region?_\n"
    "• _How many new logos did we win in Q2 2017?_\n"
    "• _Why are we losing deals to Rivalis?_\n"
    "Start with `notes:` or `data:` to choose the source yourself."
)


def build_app(service):
    from slack_bolt import App

    app = App(token=os.environ["SLACK_BOT_TOKEN"])
    lock = threading.Lock()  # one question at a time: the DuckDB connection and free LLM quota are shared

    def handle(event, say, client):
        text = MENTION.sub("", event.get("text", "")).strip()
        thread = event.get("thread_ts") or event["ts"]
        if not text or text.lower() in ("help", "hi", "hello"):
            say(text=HELP, thread_ts=thread)
            return
        try:
            client.reactions_add(channel=event["channel"], timestamp=event["ts"], name="eyes")
        except Exception:
            pass  # reactions are a nicety; missing reactions:write scope must not break answers
        with lock:
            try:
                out = service.ask(text)
                reply = out["text"]
            except Exception as e:
                logging.exception("question failed")
                reply = f"Sorry, something went wrong: {e}"
        say(text=reply[:39000], thread_ts=thread)
        try:  # swap "working on it" for "answered"
            client.reactions_remove(channel=event["channel"], timestamp=event["ts"], name="eyes")
            client.reactions_add(channel=event["channel"], timestamp=event["ts"], name="white_check_mark")
        except Exception:
            pass

    @app.event("app_mention")
    def on_mention(event, say, client):
        handle(event, say, client)

    @app.event("message")
    def on_dm(event, say, client):
        if event.get("channel_type") == "im" and not event.get("bot_id") and not event.get("subtype"):
            handle(event, say, client)

    return app


def main():
    load_dotenv()
    p = argparse.ArgumentParser(description="Run the Slack bot locally in Socket Mode.")
    p.add_argument("--target", choices=["duckdb", "snowflake"], help="default: snowflake if .env has SNOWFLAKE_ACCOUNT, else duckdb")
    p.add_argument("--profile", default="tuned", choices=["ossie", "tuned"])
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO)
    missing = [k for k in ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN") if not os.environ.get(k)]
    if missing:
        sys.exit(f"set {', '.join(missing)} in .env (see docs/setup-accounts.md)")

    from slack_bolt.adapter.socket_mode import SocketModeHandler

    from analyst.llm import ChatLLM
    from analyst.service import AnalyticsService
    from analyst.warehouse import get_warehouse

    service = AnalyticsService(ChatLLM.from_env(), get_warehouse(args.target), profile=args.profile)
    logging.info("answering from %s with model %s; Ctrl+C to stop", service.warehouse.dialect, service.llm.model)
    SocketModeHandler(build_app(service), os.environ["SLACK_APP_TOKEN"]).start()


if __name__ == "__main__":
    main()
