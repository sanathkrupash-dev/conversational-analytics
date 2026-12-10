"""Check the MCP server end to end against the Snowflake trial, the way a client uses it.

Starts mcp_server/server.py as a subprocess over stdio (exactly what Claude Desktop does),
then calls each tool: list the views, describe them, ask both for revenue by region, and
compare with the marts. Run it before you add the server to an MCP client.

  python scripts/check_mcp.py        (make mcp-check)
"""

from __future__ import annotations

import asyncio
import json
import math
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent
results: list[bool] = []


def check(ok: bool, msg: str):
    print(("  ok    " if ok else "  FAIL  ") + msg, flush=True)
    results.append(ok)


async def call(client, tool, args=None):
    res = await client.call_tool(tool, args or {})
    text = res.content[0].text if res.content else ""
    if res.is_error:
        raise RuntimeError(text)
    return json.loads(text)


async def main():
    server = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server" / "server.py")], cwd=str(ROOT))
    async with Client(server, read_timeout_seconds=120) as client:
        print("1. The server starts and offers its tools")
        tools = sorted(t.name for t in (await client.list_tools()).tools)
        check(len(tools) == 4, "tools: " + ", ".join(tools))

        print("2. list_semantic_views (logs in to Snowflake as the ANALYST role)")
        try:
            views = {v["name"].upper() for v in (await call(client, "list_semantic_views"))["views"]}
        except Exception as e:
            check(False, f"list_semantic_views: {e}")
            print("\nFix the login first: the error above says what is missing (see docs/mcp.md, Troubleshooting).")
            sys.exit(1)
        for v in ("SV_SALES", "SV_SALES_OSSIE"):
            check(v in views, f"{v} is listed")

        want = {r["regional_office"]: float(r["revenue"]) for r in (await call(client, "run_read_only_sql", {
            "sql": "select regional_office, sum(revenue_usd) as revenue from marts.mart_sales_performance group by 1"}))["rows"]}

        print("3. describe_semantic_view, then query_semantic_view: revenue by region equals the marts")
        for v in ("SV_SALES", "SV_SALES_OSSIE"):
            try:
                desc = await call(client, "describe_semantic_view", {"view": v})
                metrics = {m["name"].lower(): m["ref"] for m in desc.get("metrics", [])}
                dims = {d["name"].lower(): d["ref"] for d in desc.get("dimensions", [])}
                check("revenue" in metrics and "regional_office" in dims,
                      f"{v}: {len(metrics)} metrics, {len(dims)} dimensions (revenue = {metrics.get('revenue')})")
                out = await call(client, "query_semantic_view", {
                    "view": v, "metrics": [metrics["revenue"]], "dimensions": [dims["regional_office"]], "order_by": "1"})
                got = {r["regional_office"]: float(r["revenue"]) for r in out["rows"]}
                ok = got.keys() == want.keys() and all(math.isclose(got[k], want[k], rel_tol=1e-6) for k in want)
                check(ok, f"{v}: {len(got)} regions match the marts")
            except Exception as e:
                check(False, f"{v}: {' '.join(str(e).split())[:300]}")

        print("4. The server refuses writes")
        res = await client.call_tool("run_read_only_sql", {"sql": "create schema MCP_WRITE_TEST"})
        check(res.is_error, "run_read_only_sql rejects CREATE")

    print(f"\n{sum(results)}/{len(results)} checks passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    asyncio.run(main())
