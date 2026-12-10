"""OPTIONAL Cortex Analyst client for the evals. Not used in the free build.

NOT RUN: Cortex is off on a Snowflake trial without a payment card, and this project uses a
free LLM instead (analyst/). Kept so Cortex Analyst can be scored with the same evals if a
card is ever added. Written against the public REST docs.

What it does for one question:
  1. POST the question to the Cortex Analyst REST API with the semantic view.
  2. Take the SQL it generates.
  3. Run that SQL with the Snowflake SQL API and return the rows for scoring.

Environment variables:
  SNOWFLAKE_ACCOUNT_URL   e.g. https://<account_identifier>.snowflakecomputing.com
  SNOWFLAKE_PAT           a programmatic access token (never commit it; keep it in .env)
  SNOWFLAKE_WAREHOUSE     warehouse to run the generated SQL (X-Small is plenty)
  SNOWFLAKE_ROLE          optional

Docs: https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst/rest-api
"""

from __future__ import annotations

import json
import os
import urllib.request


class CortexAnalyst:
    def __init__(self, semantic_view: str):
        self.semantic_view = semantic_view
        self.base = os.environ["SNOWFLAKE_ACCOUNT_URL"].rstrip("/")
        self.headers = {
            "Authorization": f"Bearer {os.environ['SNOWFLAKE_PAT']}",
            "X-Snowflake-Authorization-Token-Type": "PROGRAMMATIC_ACCESS_TOKEN",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), headers=self.headers)
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read())

    def generate_sql(self, question: str) -> tuple[str | None, str]:
        body = {
            "messages": [{"role": "user", "content": [{"type": "text", "text": question}]}],
            "semantic_view": self.semantic_view,
        }
        resp = self._post("/api/v2/cortex/analyst/message", body)
        sql, text = None, []
        for part in resp.get("message", {}).get("content", []):
            if part.get("type") == "sql":
                sql = part.get("statement")
            elif part.get("type") == "text":
                text.append(part.get("text", ""))
        return sql, " ".join(text)

    def run_sql(self, sql: str) -> dict:
        body = {"statement": sql, "timeout": 60, "warehouse": os.environ.get("SNOWFLAKE_WAREHOUSE")}
        if os.environ.get("SNOWFLAKE_ROLE"):
            body["role"] = os.environ["SNOWFLAKE_ROLE"]
        resp = self._post("/api/v2/statements", body)
        cols = [c["name"] for c in resp["resultSetMetaData"]["rowType"]]
        return {"columns": cols, "rows": resp.get("data", [])}

    def answer(self, question: str) -> dict:
        sql, text = self.generate_sql(question)
        if not sql:
            # Cortex Analyst may ask a clarifying question instead of answering.
            return {"sql": None, "error": f"no SQL returned: {text[:200]}", "columns": [], "rows": []}
        return {"sql": sql, "explanation": text, **self.run_sql(sql)}
