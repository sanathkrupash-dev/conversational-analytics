"""Offline tests for the free analyst. No API key, no Snowflake: a fake LLM server stands in.

The fake server speaks the same OpenAI-compatible API as Groq, Gemini and Ollama, and
answers each eval question with its golden SQL. That exercises the real HTTP client,
prompt building, SQL extraction, the read-only guard, the retry loop and the eval scorer.

  make test        (needs `make build` first, for the DuckDB file and the Ossie document)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from analyst.llm import ChatLLM  # noqa: E402
from analyst.note_search import NoteIndex, tokenize  # noqa: E402
from analyst.router import route  # noqa: E402
from analyst.semantic_context import build_context, parse_sv_extras  # noqa: E402
from analyst.service import AnalyticsService  # noqa: E402
from analyst.text_to_sql import Analyst, UnsafeSQL, check_read_only, extract_sql  # noqa: E402
from analyst.warehouse import DuckDBWarehouse  # noqa: E402

GOLDEN = {c["question"]: c["golden_sql"] for c in yaml.safe_load((ROOT / "evals/golden_questions.yml").read_text())["cases"]}


class FakeLLMHandler(BaseHTTPRequestHandler):
    calls = 0
    fail_first_with_429 = False

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cls = type(self)
        cls.calls += 1
        if cls.fail_first_with_429:
            cls.fail_first_with_429 = False
            self.send_response(429)
            self.send_header("Retry-After", "0")
            self.end_headers()
            return
        messages = body["messages"]
        question = next(m["content"] for m in messages if m["role"] == "user")
        if messages[-1]["content"].startswith("That query failed"):
            reply = "```sql\nselect 1 as fixed\n```\nFixed."
        elif question == "break me":
            reply = "```sql\nselect no_such_column from marts.fct_opportunities\n```"
        elif question == "drop it":
            reply = "```sql\ndrop table marts.fct_opportunities\n```"
        elif question in GOLDEN:
            reply = f"```sql\n{GOLDEN[question]}\n```\nComputes the answer from the semantic layer."
        elif question.startswith("Question:"):  # call-note summary
            reply = "Deals were lost to Rivalis on integration worries [N000001]."
        else:
            reply = "CANNOT_ANSWER: not in the sales data"
        out = {"choices": [{"message": {"role": "assistant", "content": reply}}],
               "usage": {"prompt_tokens": 100, "completion_tokens": 20}}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class AnalystTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeLLMHandler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}/v1"
        cls.llm = ChatLLM(base_url=cls.base_url, model="fake")
        cls.wh = DuckDBWarehouse()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    # ---- prompt
    def test_context_profiles(self):
        tuned, ossie = build_context("tuned"), build_context("ossie")
        self.assertIn("marts.fct_opportunities AS opportunities", ossie)
        self.assertIn("win_rate = ", ossie)
        self.assertNotIn("mart_", ossie, "the LLM must not see the reporting marts the golden SQL uses")
        self.assertNotIn("Business rules", ossie)
        self.assertIn("2017-12-31", tuned)
        self.assertIn("Verified examples", tuned)
        self.assertNotIn("__opportunities", tuned)
        # Found on the trial: the model read days_to_close as a pre-summed total and refused
        # "average days to close a won deal". The tuned prompt must describe the per-deal fact.
        line = next(l for l in tuned.splitlines() if l.strip().startswith("- days_to_close"))
        self.assertIn("for this deal", line)

    def test_sv_extras_parsed(self):
        ex = parse_sv_extras()
        self.assertIn("bookings", ex.synonyms[("opportunities", "revenue")])
        self.assertIn("logos", ex.table_synonyms["accounts"])
        self.assertEqual(len(ex.verified_queries), 3)

    # ---- SQL guard
    def test_extract_and_guard(self):
        self.assertEqual(extract_sql("```sql\nSELECT 1;\n```\nok"), "SELECT 1")
        check_read_only("select 'Closed - delete me' as x, call_date from t")  # words inside strings/columns are fine
        for bad in ("drop table x", "select 1; drop table x", "select * from read_csv('/etc/passwd')",
                    "with a as (select 1) delete from t"):
            with self.assertRaises(UnsafeSQL, msg=bad):
                check_read_only(bad)

    # ---- text-to-SQL loop
    def test_answer_runs_golden(self):
        a = Analyst(self.llm, self.wh)
        res = a.answer("What is our total revenue from won deals?")
        self.assertIsNone(res["error"])
        self.assertAlmostEqual(float(res["rows"][0][0]), 10005534, delta=1)

    def test_retry_after_error(self):
        res = Analyst(self.llm, self.wh).answer("break me")
        self.assertEqual(res["attempts"], 2)
        self.assertEqual(res["rows"], [[1]])

    def test_blocked_and_cannot_answer(self):
        a = Analyst(self.llm, self.wh)
        self.assertTrue(a.answer("drop it")["error"].startswith("blocked"))
        self.assertTrue(a.answer("What's the weather?").get("cannot_answer"))

    def test_http_429_is_retried(self):
        FakeLLMHandler.fail_first_with_429 = True
        llm = ChatLLM(base_url=self.base_url, model="fake")
        self.assertIn("sql", llm.chat([{"role": "user", "content": "What is our total revenue from won deals?"}]))
        self.assertEqual(llm.usage.calls, 1)

    # ---- routing and search
    def test_router(self):
        self.assertEqual(route("Why are we losing deals to Rivalis?")[0], "notes")
        self.assertEqual(route("What is our win rate by region?")[0], "sql")
        self.assertEqual(route("How many deals mention a pilot?")[0], "sql")
        self.assertEqual(route("notes: win rate")[0:2], ("notes", "win rate"))

    def test_note_search(self):
        ix = NoteIndex.from_warehouse(self.wh)
        self.assertGreater(len(ix.notes), 10000)
        found = ix.search("Why are we losing deals to Rivalis?")
        self.assertEqual(found["filters"], {"deal_stage": "Lost"})
        self.assertTrue(all("rivalis" in n["note_text"].lower() for n in found["notes"]))
        self.assertEqual(tokenize("Objections"), ["objection"])

    def test_service_end_to_end(self):
        svc = AnalyticsService(self.llm, self.wh)
        notes = svc.ask("Why are we losing deals to Rivalis?")
        self.assertEqual(notes["route"], "notes")
        self.assertIn("[N000001]", notes["text"])
        nums = svc.ask("What is our total revenue from won deals?")
        self.assertIn("SQL that ran", nums["text"])

    # ---- the eval harness with the llm candidate
    def test_evals_llm_candidate(self):
        env = {**os.environ, "LLM_PROVIDER": "custom", "LLM_BASE_URL": self.base_url, "LLM_MODEL": "fake"}
        p = subprocess.run([sys.executable, "evals/run_evals.py", "score", "--candidate", "llm", "--min-accuracy", "1.0"],
                           cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout[-800:] + p.stderr[-800:])
        self.assertIn("29/29", p.stdout)


if __name__ == "__main__":
    unittest.main()
