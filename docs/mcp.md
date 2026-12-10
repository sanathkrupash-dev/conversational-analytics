# MCP server for the semantic views

An [MCP](https://modelcontextprotocol.io) server lets an AI client (Claude Desktop, Claude Code,
Cursor and others) use outside tools. This one gives a client read-only access to the two
Snowflake semantic views, `SV_SALES` and `SV_SALES_OSSIE`, so you can ask sales questions in the
client's chat and it answers by querying the governed metrics.

It is a second way to reach the same semantic layer as the Slack bot:

```mermaid
flowchart LR
    SV[Snowflake semantic views<br/>SV_SALES, SV_SALES_OSSIE] --> BOT[Free-LLM analyst<br/>+ Slack bot]
    SV --> MCP[MCP server<br/>mcp_server/]
    MCP <--> C[MCP client<br/>Claude Desktop / Claude Code]
```

## Decision: a small custom server (2026-12-10)

Three options were compared. The goal was something that works on the Snowflake trial
**without a payment card** (so Cortex is off), costs nothing, and uses the read-only `ANALYST` role.

| Option | Works without Cortex? | Notes | Verdict |
|---|---|---|---|
| [Snowflake-managed MCP server](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-agents-mcp) (`CREATE MCP SERVER`) | No, in practice | Documented as a Cortex AI feature. Its semantic-view tool (`CORTEX_ANALYST_MESSAGE`) is Cortex Analyst. Its SQL tool (`SYSTEM_EXECUTE_SQL`) needs the `SNOWFLAKE.CORTEX_USER` or `CORTEX_AGENT_USER` database role. Clients connect with OAuth (a security integration) or a programmatic access token plus a network policy. Not tried on the no-card trial | Use later if a card is added |
| [Snowflake-Labs open-source server](https://github.com/Snowflake-Labs/mcp) (`snowflake-labs-mcp`) | Yes: its `semantic_manager` tools are plain SQL | **Deprecated and no longer maintained**; its README tells users to move to the managed server | Rejected: deprecated |
| **Small custom server** ([`mcp_server/server.py`](../mcp_server/server.py)) on the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | Yes | About 200 lines, runs on your Mac over stdio, reuses the repo's Snowflake login (key-pair, `CA_SVC`) and read-only SQL guard | **Chosen** |

Why it costs nothing: the server only runs SQL on the trial's X-Small warehouse (guarded by the
`TRIAL_GUARD` monitor). The thinking is done by the client's own model, on your normal Claude plan.
No Cortex, no Snowflake AI credits, no new accounts.

What needs Cortex, plainly: asking Snowflake itself to turn a question into SQL (Cortex Analyst),
Cortex Search over call notes, and Cortex Agents. This server does none of these. The MCP client's
model reads the semantic view's definitions and writes the query itself.

## The tools

| Tool | What it does |
|---|---|
| `list_semantic_views` | `SHOW SEMANTIC VIEWS IN SCHEMA CONVO_ANALYTICS.SEMANTIC` |
| `describe_semantic_view` | `DESCRIBE SEMANTIC VIEW`, grouped into tables, relationships, dimensions, facts and metrics, with comments, synonyms and expressions. Each object has a `ref`: the exact name to query it by (`opportunities.revenue` in `SV_SALES`; `revenue` in `SV_SALES_OSSIE`, whose metrics are view-level) |
| `query_semantic_view` | Builds and runs `SELECT * FROM SEMANTIC_VIEW(view DIMENSIONS ... METRICS ... WHERE ...) ORDER BY ... LIMIT n`, and returns the SQL with the rows |
| `run_read_only_sql` | One `SELECT`, for example the standard SQL form `SELECT regional_office, AGG(revenue) FROM SV_SALES GROUP BY 1`, or a mart table |

Safety, in layers:
1. Snowflake: the server logs in with the **`ANALYST`** role, which can only read `MARTS` and the
   semantic views (`make sf-check` proves it cannot create anything).
2. The server: view names must be views that exist in `SEMANTIC`; metric and dimension names must be
   plain names; every statement goes through the same read-only guard as the free analyst (one
   `SELECT`, no DDL or DML); at most 1,000 rows.
3. The client: every tool is marked read-only, and clients ask before running a tool unless you allow it.

## Set it up (Mac, about 10 minutes)

You already have the repo, the virtualenv, `.env` and the key from step 3. In Terminal:

```bash
cd ~/path/to/conversational-analytics     # your copy of the repo
git pull
make setup-step3                           # installs the MCP SDK (mcp) into .venv
make mcp-test                              # offline: 8 tests, no login
make mcp-check                             # real: starts the server and queries both views on Snowflake
```

`make mcp-check` should end with `8/8 checks passed.` If it does, the server works and only the
client needs to know about it.

### Claude Desktop

```bash
make mcp-install-desktop
```

This adds a `snowflake-semantic-views` entry to
`~/Library/Application Support/Claude/claude_desktop_config.json` (your other servers stay; a
`.bak` copy is saved first). Then quit Claude Desktop completely (**Cmd+Q**) and open it again.
In a new chat, open the tools menu (the slider icon under the message box): you should see
`snowflake-semantic-views` with four tools.

Prefer to edit the file yourself? `make mcp-config` prints the JSON to paste.

### Claude Code

`make mcp-config` prints a ready-made command with your paths filled in. It looks like:

```bash
claude mcp add --scope user snowflake-semantic-views -- /Users/you/.../conversational-analytics/.venv/bin/python /Users/you/.../conversational-analytics/mcp_server/server.py
```

Then start `claude` and type `/mcp` to see it connected.

### MCP Inspector (optional, to click through the tools by hand)

Needs Node.js. `make mcp-config` prints the command; it opens a web page where you can call each tool.

## Try it

Ask the client things like:

- "Which semantic views can you see? Describe SV_SALES."
- "Using SV_SALES, what was revenue by regional office in Q4 2017?"
- "Compare win rate by product in SV_SALES and SV_SALES_OSSIE. Do they agree?"
- "Show me the SQL you ran."

"Today" for this dataset is 2017-12-31; the server tells the client that in its instructions.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `set SNOWFLAKE_ACCOUNT, ... in .env` | The server reads `.env` from the repo folder. Check it has `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER` and `SNOWFLAKE_PRIVATE_KEY_PATH` (same as for `make sf-check`) |
| `No module named 'mcp'` | Run `make setup-step3` again |
| `JWT token is invalid` or key errors | Same login as `make sf-check`; if that works, `make mcp-check` will too |
| Server missing in Claude Desktop | Quit with **Cmd+Q** (closing the window is not enough) and reopen. Logs: `~/Library/Logs/Claude/mcp-server-snowflake-semantic-views.log` |
| You moved or renamed the repo folder | The client config holds full paths: run `make mcp-install-desktop` (or the `claude mcp add` command) again |
| `unknown semantic view` | Only views in `CONVO_ANALYTICS.SEMANTIC` are allowed; run `make sf-build sf-publish` if one is missing |

## If a card is added later

The Snowflake-managed server becomes the natural upgrade: one `CREATE MCP SERVER` object with a
`CORTEX_ANALYST_MESSAGE` tool per semantic view (Snowflake does the text-to-SQL), a
`CORTEX_SEARCH_SERVICE_QUERY` tool for call notes, and OAuth for clients. Compare it with this server
using the same evals.
