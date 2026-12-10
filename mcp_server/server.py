"""A small, read-only MCP server for the Snowflake semantic views.

Any MCP client (Claude Desktop, Claude Code, Cursor, the MCP Inspector) can use it to list
the semantic views in CONVO_ANALYTICS.SEMANTIC, see their metrics and dimensions, and query
them with the SEMANTIC_VIEW() clause. The client's own model writes the questions; this
server only runs SQL, so it needs no Cortex and no payment card (see docs/mcp.md).

Safety: it logs in as the CA_SVC service user with the read-only ANALYST role, accepts only
views that exist in the SEMANTIC schema, and passes every statement through the same
read-only guard as the free analyst (one SELECT, no DDL/DML).

Run by an MCP client over stdio:
  .venv/bin/python mcp_server/server.py     (make mcp-config prints the client settings)
"""

from __future__ import annotations

import datetime as dt
import decimal
import functools
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402
from mcp.types import ToolAnnotations  # noqa: E402

from analyst.env import load_dotenv  # noqa: E402
from analyst.text_to_sql import check_read_only  # noqa: E402

SCHEMA = "SEMANTIC"
MAX_ROWS = 1000
# A metric, dimension or fact name: `revenue` or `opportunities.revenue`.
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*(\.[A-Za-z_][A-Za-z0-9_$]*)?$")
# DESCRIBE SEMANTIC VIEW properties worth showing to a model (the rest is noise).
USEFUL = {"COMMENT", "SYNONYMS", "DATA_TYPE", "EXPRESSION", "TABLE", "BASE_TABLE_NAME", "PRIMARY_KEY",
          "REF_TABLE", "FOREIGN_KEY", "REF_KEY"}
GROUPS = {"TABLE": "tables", "RELATIONSHIP": "relationships", "DIMENSION": "dimensions", "FACT": "facts",
          "METRIC": "metrics", "DERIVED_METRIC": "metrics"}

INSTRUCTIONS = """\
Read-only access to the sales semantic views of the conversational analytics prototype
(Snowflake, database CONVO_ANALYTICS, schema SEMANTIC). Data: Maven CRM sales opportunities
plus synthetic leads; "today" for this data is 2017-12-31, so "last quarter" means 2017 Q3 only
if the user says so, otherwise Q4 2017 is the latest full quarter.

How to answer a question:
1. list_semantic_views, then describe_semantic_view on the view you need (SV_SALES is the
   tuned one with synonyms; SV_SALES_OSSIE is built from the Apache Ossie document).
2. query_semantic_view with metric and dimension names exactly as the `ref` field from
   describe_semantic_view gives them (SV_SALES: opportunities.revenue; SV_SALES_OSSIE: revenue).
3. Say which view, metrics and filters you used, and show the SQL the tool returns.
"""


class UnsafeRequest(ValueError):
    pass


def _jsonable(v):
    if isinstance(v, decimal.Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, (dt.date, dt.datetime, dt.time)):
        return v.isoformat()
    if isinstance(v, bytes):
        return v.hex()
    return v


def _rows(res: dict) -> list[dict]:
    cols = [c.lower() for c in res["columns"]]
    return [{c: _jsonable(v) for c, v in zip(cols, r)} for r in res["rows"]]


def _names(kind: str, values: list[str] | None) -> list[str]:
    out = []
    for v in values or []:
        v = v.strip()
        if not NAME.match(v):
            raise UnsafeRequest(f"{kind} {v!r} is not a plain name like revenue or opportunities.revenue")
        out.append(v)
    return out


def build_semantic_query(fq_view: str, metrics=None, dimensions=None, facts=None,
                         where: str | None = None, order_by: str | None = None, limit: int = 100) -> str:
    """SELECT * FROM SEMANTIC_VIEW(view DIMENSIONS ... METRICS ... WHERE ...) ORDER BY ... LIMIT n."""
    metrics, dimensions, facts = _names("metric", metrics), _names("dimension", dimensions), _names("fact", facts)
    if not (metrics or dimensions or facts):
        raise UnsafeRequest("ask for at least one metric, dimension or fact")
    if metrics and facts:
        raise UnsafeRequest("a semantic view query can have METRICS or FACTS, not both")
    clauses = [fq_view]
    if dimensions:
        clauses.append("dimensions " + ", ".join(dimensions))
    if facts:
        clauses.append("facts " + ", ".join(facts))
    if metrics:
        clauses.append("metrics " + ", ".join(metrics))
    if where and where.strip():
        clauses.append("where " + where.strip())
    sql = "select * from semantic_view(\n  " + "\n  ".join(clauses) + "\n)"
    if order_by and order_by.strip():
        sql += "\norder by " + order_by.strip()
    sql += f"\nlimit {max(1, min(int(limit), MAX_ROWS))}"
    return check_read_only(sql)


class SemanticViews:
    """The Snowflake side: a lazily opened, read-only connection and the three operations."""

    def __init__(self, warehouse=None, database: str | None = None):
        self._wh = warehouse
        self.database = (database or os.environ.get("SNOWFLAKE_DATABASE") or "CONVO_ANALYTICS").upper()

    @property
    def wh(self):
        if self._wh is None:
            from analyst.warehouse import SnowflakeWarehouse

            load_dotenv()
            # ANALYST: the read-only role from snowflake/01_setup.sql, never TRANSFORMER.
            self._wh = SnowflakeWarehouse.from_env(role=os.environ.get("SNOWFLAKE_ANALYST_ROLE", "ANALYST"))
        return self._wh

    def run(self, sql: str, max_rows: int | None = MAX_ROWS) -> dict:
        try:
            return self.wh.run(sql, max_rows=max_rows)
        except Exception as e:  # a session idle for hours expires: reconnect once
            if self._wh is not None and "expired" in str(e).lower():
                self._wh = None
                return self.wh.run(sql, max_rows=max_rows)
            raise

    def list_views(self) -> list[dict]:
        res = self.run(f"show semantic views in schema {self.database}.{SCHEMA}", max_rows=None)
        return [{"name": r["name"], "fq_name": f"{self.database}.{SCHEMA}.{r['name']}", "comment": r.get("comment") or ""}
                for r in _rows(res)]

    def resolve(self, view: str) -> str:
        """Accept SV_SALES or CONVO_ANALYTICS.SEMANTIC.SV_SALES, only for views that exist."""
        short = view.strip().strip('"').split(".")[-1].upper()
        known = {v["name"].upper(): v["fq_name"] for v in self.list_views()}
        if short not in known:
            raise UnsafeRequest(f"unknown semantic view {view!r}; available: {', '.join(sorted(known)) or 'none'}")
        return known[short]

    def describe(self, view: str) -> dict:
        fq = self.resolve(view)
        res = _rows(self.run(f"describe semantic view {fq}", max_rows=None))
        objects: dict[tuple, dict] = {}
        private: set[tuple] = set()
        for r in res:
            kind = (r.get("object_kind") or "").upper()
            name, parent = r.get("object_name"), r.get("parent_entity")
            if kind not in GROUPS or not name:
                continue  # view-level properties, custom instructions, verified queries
            key = (kind, parent, name)
            # View-level (derived) metrics have no parent table and are queried by bare name.
            obj = objects.setdefault(key, {"name": name, "ref": f"{parent}.{name}" if parent and kind != "TABLE" else name})
            if kind == "DERIVED_METRIC":
                obj["derived"] = True
            prop, value = (r.get("property") or "").upper(), r.get("property_value")
            if prop == "ACCESS_MODIFIER" and str(value).upper() == "PRIVATE":
                private.add(key)  # usable inside the view only, not in a query
            elif prop in USEFUL and value not in (None, ""):
                obj[prop.lower()] = value
        out: dict[str, object] = {"view": fq}
        for key, obj in objects.items():
            if key not in private:
                out.setdefault(GROUPS[key[0]], []).append(obj)
        return out

    def query(self, view: str, **kw) -> dict:
        sql = build_semantic_query(self.resolve(view), **kw)
        res = self.run(sql)
        return {"sql": sql, "row_count": len(res["rows"]), "rows": _rows(res)}

    def sql(self, sql: str, limit: int = 100) -> dict:
        sql = check_read_only(sql.strip().rstrip(";").strip())
        res = self.run(sql, max_rows=max(1, min(int(limit), MAX_ROWS)))
        return {"sql": sql, "row_count": len(res["rows"]), "rows": _rows(res)}


def _errors_to_model(fn):
    """Show the model why a call failed (bad name, unsafe SQL, Snowflake's error text) so it
    can fix the query, instead of the SDK's generic 'Error executing tool'."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            msg = " ".join(str(e).split())[:1000] or type(e).__name__
            raise ToolError(msg) from e
    return wrapper


def create_server(views: SemanticViews | None = None) -> MCPServer:
    views = views or SemanticViews()
    server = MCPServer(name="snowflake-semantic-views", instructions=INSTRUCTIONS)
    ro = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

    @server.tool(annotations=ro)
    @_errors_to_model
    def list_semantic_views() -> dict:
        """List the semantic views in CONVO_ANALYTICS.SEMANTIC with their descriptions."""
        return {"views": views.list_views()}

    @server.tool(annotations=ro)
    @_errors_to_model
    def describe_semantic_view(view: str) -> dict:
        """Show a semantic view's tables, relationships, dimensions, facts and metrics, with
        comments and synonyms. Use each object's `ref` as the name in query_semantic_view."""
        return views.describe(view)

    @server.tool(annotations=ro)
    @_errors_to_model
    def query_semantic_view(view: str, metrics: list[str] | None = None, dimensions: list[str] | None = None,
                            facts: list[str] | None = None, where: str | None = None,
                            order_by: str | None = None, limit: int = 100) -> dict:
        """Query a semantic view with SEMANTIC_VIEW(): Snowflake writes the joins and aggregation.

        view: e.g. SV_SALES. metrics/dimensions/facts: names as `ref` in describe_semantic_view,
        e.g. ["opportunities.revenue"], ["sales_agents.regional_office"]. where: a filter on
        dimensions, e.g. "opportunities.close_date >= '2017-10-01'". order_by: output columns,
        e.g. "revenue desc". Returns the SQL it ran and up to `limit` rows (max 1000)."""
        return views.query(view, metrics=metrics, dimensions=dimensions, facts=facts,
                           where=where, order_by=order_by, limit=limit)

    @server.tool(annotations=ro)
    @_errors_to_model
    def run_read_only_sql(sql: str, limit: int = 100) -> dict:
        """Run one read-only SELECT, e.g. the standard SQL form of a semantic view query:
        SELECT regional_office, AGG(revenue) FROM CONVO_ANALYTICS.SEMANTIC.SV_SALES GROUP BY 1.
        The ANALYST role can also read the CONVO_ANALYTICS.MARTS tables. Prefer query_semantic_view."""
        return views.sql(sql, limit=limit)

    return server


def main():
    create_server().run()  # stdio: the client starts this process and talks over stdin/stdout


if __name__ == "__main__":
    main()
