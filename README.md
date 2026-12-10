# Conversational Analytics

Ask sales questions in Slack, get answers from governed data.

A learning prototype that takes a B2B sales dataset from raw CSVs to a Slack bot:
**dbt** models the data, **Snowflake semantic views** define the business metrics
(written to the **OSI / Apache Ossie** open standard), a **free LLM** turns questions
into SQL using those definitions, keyword search finds relevant call notes, and **Slack**
is where people ask. Built to cost nothing: no payment card anywhere, so Snowflake Cortex
stays off and the [free analyst](docs/analyst.md) does its job instead.

> "How many new logos did we win last quarter in the West region?"
> "What's our lead-to-win conversion rate by lead source?"
> "Why are we losing deals to Rivalis?"

## Architecture

```mermaid
flowchart LR
    D[Maven CRM +<br/>synthetic leads & notes] --> DBT[dbt Core]
    DBT --> SV[Snowflake<br/>semantic view]
    DBT --> CS[Call-note search]
    OSI[(OSI metric<br/>definitions)] -.-> SV
    SV --> CA[Free LLM<br/>text-to-SQL]
    OSI -.-> CA
    CA --> BOT[Slack bot]
    CS --> BOT
    BOT <--> U((Employee))
```

Details: [architecture](docs/architecture.md) · [data model](docs/data-model.md) · [semantic layer](docs/semantic-layer.md) · [free analyst](docs/analyst.md) · [evals](docs/evals.md) · [MCP server](docs/mcp.md)

## Status

| Step | What | Status |
|---|---|---|
| 1 | Repo, data, dbt on DuckDB, accounts | Done |
| 2 | dbt marts, OSI metrics, semantic view definitions, automated evals | Done (local) |
| 3 | Snowflake semantic views, free-LLM analyst + note search behind a Slack bot, evals on the LLM | Done: both semantic views verified on Snowflake, evals 26/29 baseline → 29/29 tuned, bot live in Slack |
| 3b | MCP server so Claude Desktop / Claude Code can query the semantic views (no Cortex) | Built; [setup](docs/mcp.md) |
| 4 | Write-up and demo | Planned |

Full plan: [docs/plan.md](docs/plan.md)

## Run it locally (free, no accounts)

Requires Python 3.10+.

```bash
make setup     # virtualenv + dbt Core + DuckDB
# download the Maven CRM zip to data/crm_sales_opportunities.zip
# (see dbt/seeds/maven_crm/README.md)
make data      # unzip CSVs + generate synthetic leads and call notes
make build     # dbt seed + run + test on DuckDB (also writes the Ossie document)
make validate  # check the semantic layer against the marts
make evals     # eval self-check; `make evals-demo` scores a flawed analyst
make docs      # lineage and model docs at http://localhost:8080
make test      # offline tests of the analyst, search and eval harness (fake LLM)
```

### Step 3: free LLM, Snowflake trial, Slack ([setup](docs/setup-accounts.md))

```bash
make setup-step3                              # dbt-snowflake + Slack Bolt, creates .env
make ask Q="What is our win rate by region?"  # needs a free Groq key in .env
make evals-llm PROFILE=ossie                  # score the LLM: baseline prompt, then PROFILE=tuned
make sf-build sf-publish sf-check             # Snowflake trial: build, publish Ossie view, check both views
make bot TARGET=snowflake                     # Slack bot, Socket Mode, runs locally
```

### MCP server for the semantic views ([setup](docs/mcp.md))

```bash
make mcp-check            # start the server like a client does, query both views on Snowflake
make mcp-install-desktop  # add it to Claude Desktop (or `make mcp-config` for Claude Code)
```

## Repo layout

```
dbt/
  models/staging/        cleaned 1:1 views of each source
  models/intermediate/   deal flags and new-logo logic
  models/marts/          facts and dimensions the semantic view sits on
  models/marts/reporting/  pipeline, funnel, new logos, rep performance
  models/marts/_semantic_models.yml  metrics (exported as Apache Ossie)
  models/semantic/       Snowflake semantic view (Snowflake only)
  seeds/maven_crm/       Maven CSVs (downloaded, not committed)
  seeds/synthetic/       generated leads and call notes (not committed)
  tests/                 custom data tests
scripts/generate_synthetic.py   deterministic synthetic layer
scripts/validate_semantic_layer.py  local checks of the semantic layer
scripts/check_snowflake.py  checks both semantic views on Snowflake
analyst/                 free text-to-SQL + call-note search (stands in for Cortex)
bot/                     Slack bot (Socket Mode) and app manifest
mcp_server/              read-only MCP server for the semantic views (Claude Desktop, Claude Code)
snowflake/               trial setup (guardrails, roles) and exploration SQL
evals/                   golden questions, expected answers, scorer
tests/                   offline tests with a fake LLM server and a fake Snowflake
docs/                    plan, architecture, data model, account setup
```

## Data

- **[Maven Analytics CRM Sales Opportunities](https://mavenanalytics.io/data-playground/crm-sales-opportunities)**: about 8,800 B2B opportunities across 85 accounts, 7 products and 35 sales agents.
- Covers deals engaged October 2016 to closed December 2017: 4,238 won (about $10.0M), 2,473 lost, 2,089 still open; win rate 63%. Every one of the 85 accounts has at least one win, so all 85 count as new logos over the period.
- **Synthetic layer** ([script](scripts/generate_synthetic.py)): 14,080 leads that convert into those opportunities (plus unconverted ones), and 17,207 short call notes (1 to 3 per deal), so there is a full funnel and free text to search. All names are made up.

## Cost

Built to cost nothing: dbt Core and DuckDB are open source, Slack is a free workspace with
the bot running locally, the LLM is a free tier (Groq by default, or a local model), and
Snowflake is a 30-day trial without a card, with guardrails
([docs/setup-accounts.md](docs/setup-accounts.md)).

## License

MIT
