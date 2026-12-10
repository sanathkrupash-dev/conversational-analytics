"""Run SQL on the local DuckDB file or on the Snowflake trial, with the same interface.

Snowflake uses the same environment variables as the dbt profile (key-pair auth), but a
read-only role, so nothing the LLM writes can change data:
  SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_PRIVATE_KEY_PATH,
  SNOWFLAKE_ANALYST_ROLE (default ANALYST: the read-only role from snowflake/01_setup.sql),
  SNOWFLAKE_WAREHOUSE, SNOWFLAKE_DATABASE
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DUCKDB = Path(os.environ.get("DUCKDB_PATH", ROOT / "conversational_analytics.duckdb"))
MAX_ROWS = 1000


class DuckDBWarehouse:
    dialect = "duckdb"

    def __init__(self, path: Path = DEFAULT_DUCKDB):
        import duckdb

        if not Path(path).exists():
            raise FileNotFoundError(f"{path} not found. Run `make build` first.")
        # read_only: the analyst can never change the local warehouse.
        self.con = duckdb.connect(str(path), read_only=True)

    def run(self, sql: str, max_rows: int | None = MAX_ROWS) -> dict:
        cur = self.con.execute(sql)
        rows = cur.fetchall() if max_rows is None else cur.fetchmany(max_rows)
        return {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in rows]}


class SnowflakeWarehouse:
    dialect = "snowflake"

    def __init__(self, **params):
        import snowflake.connector  # installed with dbt-snowflake (requirements-snowflake.txt)

        self.con = snowflake.connector.connect(**params)

    @classmethod
    def from_env(cls, role: str | None = None) -> "SnowflakeWarehouse":
        env = os.environ
        missing = [k for k in ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_PRIVATE_KEY_PATH") if not env.get(k)]
        if missing:
            raise RuntimeError(f"set {', '.join(missing)} in .env (see docs/setup-accounts.md)")
        return cls(
            account=env["SNOWFLAKE_ACCOUNT"],
            user=env["SNOWFLAKE_USER"],
            private_key_file=os.path.expanduser(env["SNOWFLAKE_PRIVATE_KEY_PATH"]),
            role=role or env.get("SNOWFLAKE_ANALYST_ROLE", "ANALYST"),
            warehouse=env.get("SNOWFLAKE_WAREHOUSE", "TRANSFORM_XS"),
            database=env.get("SNOWFLAKE_DATABASE", "CONVO_ANALYTICS"),
            schema="MARTS",
            session_parameters={"STATEMENT_TIMEOUT_IN_SECONDS": 60, "QUERY_TAG": "conversational-analytics"},
        )

    def run(self, sql: str, max_rows: int | None = MAX_ROWS) -> dict:
        cur = self.con.cursor()
        try:
            cur.execute(sql)
            rows = cur.fetchall() if max_rows is None else cur.fetchmany(max_rows)
            return {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in rows]}
        finally:
            cur.close()


def default_target() -> str:
    """Snowflake once .env names an account, else the local DuckDB file."""
    return "snowflake" if os.environ.get("SNOWFLAKE_ACCOUNT") else "duckdb"


def get_warehouse(target: str | None = None):
    target = target or default_target()
    if target == "duckdb":
        return DuckDBWarehouse()
    if target == "snowflake":
        return SnowflakeWarehouse.from_env()
    raise ValueError(f"unknown target {target!r} (duckdb | snowflake)")
