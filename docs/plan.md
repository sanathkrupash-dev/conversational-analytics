# Project plan

**Goal:** learn how to build conversational analytics end to end, and leave a clear,
reproducible portfolio piece. Use case: any employee can ask sales questions in Slack
(pipeline, lead conversion, new logos) and get a trustworthy answer.

**Constraints:** zero spend. Free tiers and trials only, used for learning and testing.

## Step 1. Repo, data and accounts (about 1 day)  ✓ done

- [x] GitHub repo (private while building, made public in step 4) with README, architecture diagram and `docs/`
- [x] dbt Core project that runs locally on DuckDB (no accounts needed)
- [x] Synthetic layer generator: leads that convert into Maven opportunities, and call notes
- [x] Load the Maven CRM dataset and build on DuckDB (all 52 models, seeds and tests pass)
- [x] Create a free Slack workspace (see [setup-accounts.md](setup-accounts.md))
- [ ] Snowflake trial: **wait** until step 3, so the 30-day clock is not wasted

## Step 2. dbt models, semantic layer and evals (local, free)  ✓ done

- [x] Reporting marts: pipeline, conversion funnel, new logos, rep / manager / region performance, with tests (88 build steps pass)
- [x] Metrics in the dbt semantic layer, exported by dbt Core 1.12 as an Apache Ossie (OSI) document
- [x] Snowflake semantic view written with the `dbt_semantic_view` package: synonyms, SQL instructions, verified queries
- [x] Local validation of both against DuckDB (`make validate`); see [semantic-layer.md](semantic-layer.md)
- [x] Automated evals: 29 golden questions, a scorer, and a demo run (`make evals-demo`); see [evals.md](evals.md)
- Moved to step 3: start the Snowflake trial, so the 30-day clock starts only when there is something to deploy

## Step 3. Snowflake + a free LLM behind Slack  ✓ done

**Decision (2026-12-10): no payment card on the Snowflake trial**, so Cortex Analyst and Cortex
Search stay off. Snowflake still runs dbt and the semantic views (plain SQL objects, no AI
needed). A free LLM does text-to-SQL over the semantic layer and summarises call notes
([analyst.md](analyst.md)). The Cortex code stays in the repo as an option if a card is ever added.

Built and tested offline (`make test`):
- [x] Free analyst: prompt generated from the semantic layer (Ossie document, plus `sv_sales.sql` extras), read-only SQL guard, one self-repair retry ([`analyst/`](../analyst/))
- [x] Call-note search: attribute filters + BM25 ranking + LLM summary citing note ids
- [x] Slack Bolt bot in Socket Mode, run locally; replies show the answer and the SQL or source notes ([`bot/`](../bot/))
- [x] Evals score the free LLM: `ossie` prompt (baseline) vs `tuned` prompt, on DuckDB or Snowflake; generated SQL saved for free re-scoring
- [x] Snowflake setup script with guardrails and a read-only role ([`snowflake/01_setup.sql`](../snowflake/01_setup.sql)) and an automatic check of both semantic views ([`scripts/check_snowflake.py`](../scripts/check_snowflake.py))

To do with your accounts ([setup-accounts.md](setup-accounts.md)):
- [x] Groq free API key in `.env`; `make ask` answers on Snowflake (2026-12-10)
- [x] Start the Snowflake trial (no card) and run `snowflake/01_setup.sql` (2026-12-10)
- [x] `make sf-build`: all 89 steps pass on Snowflake, including `SV_SALES` from `sv_sales.sql` (2026-12-10)
- [x] `make sf-publish`: `SV_SALES_OSSIE` published from the Ossie document, after two fixes found on the trial (metric formulas on declared fields; metrics are view-level in the Ossie view). See [semantic-layer.md](semantic-layer.md)
- [x] **First test what step 2 couldn't:** `make sf-check` passes 44/44 on the trial (both semantic views exist, all 18 metrics match the marts through each view, both query forms work, ANALYST is read-only) (2026-12-10)
- [x] `make sf-evals-golden`: golden SQL scores 100% on Snowflake too
- [x] Evals on the free LLM (`openai/gpt-oss-120b` on Groq, SQL on Snowflake): **baseline `ossie` 26/29 (90%)**, failing the two "what is today" traps and won-only days to close. **Tuned 28/29 (97%)**: both date traps fixed by the business rules. The last failure was the prompt showing `days_to_close` as a pre-summed total; after fixing that description, **29/29**
- [x] Evals ran with `TARGET=snowflake`
- [x] Slack app from `bot/manifest.yml`; the bot answers in the workspace with the result and the SQL that ran (2026-12-10)

Stretch, if time allows:
- Free local embeddings (for example a small sentence-transformers model) for hybrid note search
- Let the LLM query the semantic view directly (`SELECT ..., AGG(metric) FROM SV_SALES`) instead of the tables, and compare eval scores
- Optional, only if a card is added later: score Cortex Analyst with the same evals (`--candidate cortex`)

## Step 3b. MCP server for the semantic views  (built 2026-12-10)

San asked for a Snowflake MCP before the write-up, so any MCP client can list and query the
semantic views. **Decision:** a small custom server on the official MCP Python SDK, read-only
`ANALYST` role, no Cortex. The Snowflake-managed MCP server is a Cortex feature (its semantic-view
tool is Cortex Analyst), and the Snowflake-Labs open-source server is deprecated. Details and
setup: [mcp.md](mcp.md).

- [x] `mcp_server/`: list, describe and query semantic views (`SEMANTIC_VIEW()`), plus one read-only SELECT tool
- [x] Offline tests through a real MCP client with a fake Snowflake (`make mcp-test`)
- [ ] `make mcp-check` passes on the trial
- [ ] Claude Desktop (or Claude Code) answers a question through the server

## Step 4. Portfolio write-up  ✓ written (2026-12-10)

MCP is left out of the write-up for now (mentioned once as built, not yet demoed).

- [x] README rewritten as the project's front page: results, architecture, how to run, cost, lessons, next steps
- [x] [Case study](case-study.md): problem, approach, evals and what moved the score, OSI lessons, limitations
- [x] Screenshots: Slack answer, baseline and tuned eval reports ([docs/images](images/README.md))
- [ ] Make the repo public

## Cost guardrails

| Service | Free option | Guardrail |
|---|---|---|
| dbt | dbt Core (open source) | Develop on DuckDB first |
| Snowflake | 30-day trial, no card | X-Small warehouse, 60 s auto-suspend, account resource monitor (20 credits, suspends at 100%). Cortex stays off. Trial suspends at the end, no auto-upgrade |
| LLM | Groq free tier, no card (or Gemini free tier, or Ollama locally) | Free-tier rate limits; client backs off on 429. Eval answers saved so re-scoring costs nothing |
| Slack | Free workspace | Bot runs locally in Socket Mode |

## References

- [OSI specs finalized (Snowflake blog)](https://www.snowflake.com/en/blog/open-semantic-interchanges-specs-finalized/)
- [Getting started with dbt and semantic views using Apache Ossie](https://www.snowflake.com/en/developers/guides/getting-started-with-dbt-and-semantic-views-using-apache-ossie/)
- [dbt semantic view package](https://www.snowflake.com/en/engineering-blog/dbt-semantic-view-package/)
- [Apache Ossie](https://github.com/apache/ossie)
- [Querying semantic views](https://docs.snowflake.com/en/user-guide/views-semantic/querying)
- [Snowflake-managed MCP server](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-agents-mcp) and [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [Snowflake trial accounts](https://docs.snowflake.com/en/user-guide/admin-trial-account)
- [Groq rate limits](https://console.groq.com/docs/rate-limits)
- [Cortex Analyst verified query repository](https://docs.snowflake.com/en/user-guide/views-semantic/verified-query-repository) (optional path)
- [Maven CRM Sales Opportunities dataset](https://mavenanalytics.io/data-playground/crm-sales-opportunities)
