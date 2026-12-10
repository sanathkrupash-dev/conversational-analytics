"""Offline tests for the MCP server (mcp_server/server.py). No Snowflake: a fake warehouse
answers SHOW / DESCRIBE / SEMANTIC_VIEW() with canned rows shaped like Snowflake's.

The tests talk to the server through a real MCP client (in-process), so they cover tool
discovery, argument validation, the read-only guard and the SQL each tool sends.

  make test
"""

from __future__ import annotations

import asyncio
import decimal
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from mcp import Client

    from mcp_server.server import SemanticViews, UnsafeRequest, build_semantic_query, create_server
except ImportError:  # mcp is in requirements-snowflake.txt (make setup-step3)
    Client = None

DESCRIBE_COLS = ["object_kind", "object_name", "parent_entity", "property", "property_value"]
DESCRIBE_ROWS = [
    ["TABLE", "opportunities", None, "BASE_TABLE_NAME", "FCT_OPPORTUNITIES"],
    ["DIMENSION", "regional_office", "sales_agents", "DATA_TYPE", "VARCHAR"],
    ["DIMENSION", "regional_office", "sales_agents", "SYNONYMS", '["region"]'],
    ["METRIC", "revenue", "opportunities", "EXPRESSION", "SUM(opportunities.revenue_usd)"],
    ["METRIC", "revenue", "opportunities", "COMMENT", "Won deal value in USD"],
    ["METRIC", "revenue", "opportunities", "SOME_NOISE", "x"],
    ["METRIC", "hidden_helper", "opportunities", "ACCESS_MODIFIER", "PRIVATE"],
    ["DERIVED_METRIC", "win_rate", None, "EXPRESSION", "won_deals / closed_deals"],
    ["AI_VERIFIED_QUERY", "vq1", None, "SQL", "select 1"],
    [None, None, None, "COMMENT", "view comment"],
]


class FakeWarehouse:
    dialect = "snowflake"

    def __init__(self):
        self.sql: list[str] = []

    def run(self, sql, max_rows=1000):
        self.sql.append(sql)
        s = sql.lower()
        if s.startswith("show semantic views"):
            return {"columns": ["created_on", "name", "database_name", "schema_name", "comment"],
                    "rows": [["2026-12-10", "SV_SALES", "CONVO_ANALYTICS", "SEMANTIC", "Tuned"],
                             ["2026-12-10", "SV_SALES_OSSIE", "CONVO_ANALYTICS", "SEMANTIC", None]]}
        if s.startswith("describe semantic view"):
            return {"columns": DESCRIBE_COLS, "rows": DESCRIBE_ROWS}
        return {"columns": ["REGIONAL_OFFICE", "REVENUE"],
                "rows": [["West", decimal.Decimal("3568647")], ["Central", decimal.Decimal("3346293.5")]]}


@unittest.skipIf(Client is None, "mcp not installed: make setup-step3")
class MCPServerTest(unittest.TestCase):
    def setUp(self):
        self.wh = FakeWarehouse()
        self.server = create_server(SemanticViews(self.wh, database="CONVO_ANALYTICS"))

    def call(self, tool, args=None):
        async def go():
            async with Client(self.server) as client:
                return await client.call_tool(tool, args or {})
        res = asyncio.run(go())
        text = res.content[0].text if res.content else ""
        return res, text

    def test_lists_four_read_only_tools(self):
        async def go():
            async with Client(self.server) as client:
                return await client.list_tools()
        tools = {t.name: t for t in asyncio.run(go()).tools}
        self.assertEqual(set(tools), {"list_semantic_views", "describe_semantic_view", "query_semantic_view", "run_read_only_sql"})
        self.assertTrue(all(t.annotations.read_only_hint for t in tools.values()))

    def test_list_views(self):
        res, text = self.call("list_semantic_views")
        self.assertFalse(res.is_error, text)
        self.assertIn("CONVO_ANALYTICS.SEMANTIC.SV_SALES_OSSIE", text)
        self.assertEqual(self.wh.sql[-1], "show semantic views in schema CONVO_ANALYTICS.SEMANTIC")

    def test_describe_groups_objects_and_gives_refs(self):
        res, text = self.call("describe_semantic_view", {"view": "sv_sales"})
        self.assertFalse(res.is_error, text)
        out = json.loads(text)
        self.assertEqual(out["metrics"][0]["ref"], "opportunities.revenue")
        self.assertEqual(out["metrics"][0]["comment"], "Won deal value in USD")
        self.assertNotIn("some_noise", out["metrics"][0])
        self.assertEqual(out["dimensions"][0]["ref"], "sales_agents.regional_office")
        self.assertEqual(out["tables"][0]["ref"], "opportunities")
        self.assertEqual([m["ref"] for m in out["metrics"]], ["opportunities.revenue", "win_rate"])  # private one hidden
        self.assertTrue(out["metrics"][1]["derived"])
        self.assertEqual(set(out), {"view", "tables", "dimensions", "metrics"})

    def test_query_builds_semantic_view_sql(self):
        res, text = self.call("query_semantic_view", {
            "view": "SV_SALES", "metrics": ["opportunities.revenue"], "dimensions": ["sales_agents.regional_office"],
            "where": "opportunities.close_date >= '2017-10-01'", "order_by": "revenue desc", "limit": 5})
        self.assertFalse(res.is_error, text)
        out = json.loads(text)
        self.assertEqual(out["rows"][0], {"regional_office": "West", "revenue": 3568647})
        self.assertEqual(out["rows"][1]["revenue"], 3346293.5)
        self.assertEqual(self.wh.sql[-1], out["sql"])
        self.assertTrue(out["sql"].startswith("select * from semantic_view(\n  CONVO_ANALYTICS.SEMANTIC.SV_SALES\n"))
        self.assertIn("dimensions sales_agents.regional_office\n  metrics opportunities.revenue\n  where", out["sql"])
        self.assertTrue(out["sql"].endswith("order by revenue desc\nlimit 5"))

    def test_rejects_unknown_view_and_bad_names(self):
        res, text = self.call("query_semantic_view", {"view": "MARTS.FCT_OPPORTUNITIES", "metrics": ["x"]})
        self.assertTrue(res.is_error)
        self.assertIn("unknown semantic view", text)
        res, text = self.call("query_semantic_view", {"view": "SV_SALES", "metrics": ["revenue) union select 1 --"]})
        self.assertTrue(res.is_error)
        self.assertIn("not a plain name", text)

    def test_where_cannot_smuggle_a_second_statement(self):
        res, text = self.call("query_semantic_view", {"view": "SV_SALES", "metrics": ["revenue"],
                                                     "where": "1=1); drop table x; --"})
        self.assertTrue(res.is_error)
        self.assertFalse(any("drop" in s.lower() for s in self.wh.sql))

    def test_run_read_only_sql(self):
        res, text = self.call("run_read_only_sql", {"sql": "select regional_office, agg(revenue) from CONVO_ANALYTICS.SEMANTIC.SV_SALES group by 1;"})
        self.assertFalse(res.is_error, text)
        self.assertFalse(self.wh.sql[-1].endswith(";"))
        res, text = self.call("run_read_only_sql", {"sql": "create table t as select 1"})
        self.assertTrue(res.is_error)
        self.assertNotIn("create table t as select 1", self.wh.sql)

    def test_build_query_rules(self):
        with self.assertRaises(UnsafeRequest):
            build_semantic_query("V")
        with self.assertRaises(UnsafeRequest):
            build_semantic_query("V", metrics=["a"], facts=["b"])
        self.assertTrue(build_semantic_query("V", metrics=["a"], limit=10**6).endswith("limit 1000"))


if __name__ == "__main__":
    unittest.main()
