# Conversational Analytics

**Ask sales questions in Slack, get answers from governed data, and prove the answers are right.**

An end-to-end learning prototype: a B2B sales dataset goes from raw CSVs to a Slack bot that
answers questions like *"Which region had the most revenue last quarter?"* with the number **and the SQL
that produced it**. **dbt** models the data, **Snowflake semantic views** define the business
metrics (written to the **OSI / Apache Ossie** open standard), an LLM turns questions into SQL
using only those definitions, and an **automated eval suite** of 29 golden questions measures
how often it gets the answer right.

Everything ran on a real Snowflake trial and a real Slack workspace, and the whole project
cost **$0**: no payment card anywhere.

| | Result |
|---|---|
| dbt build on Snowflake | **89 / 89** models, seeds and tests pass |
| Semantic views checked against the marts | **44 / 44** checks pass on both views |
| Text-to-SQL accuracy, baseline (OSI definitions only) | **26 / 29 (90%)** |
| Text-to-SQL accuracy, tuned semantic layer | **29 / 29 (100%)** |
| Cost | **$0** (Snowflake trial without a card, free LLM tier, free Slack) |

Read the full story in the **[case study](docs/case-study.md)**.

<p align="center">
  <img src="docs/images/slack-answer.png" width="480"
       alt="The sales-analyst Slack bot answering which region had the most revenue last quarter: West, $989,861, with the SQL that ran">
</p>

## What it does

An employee asks a question in Slack. The bot decides whether it is a **numbers** question or a
**why** question:

- **Numbers** ("Which region had the most revenue last quarter?"): an LLM writes SQL from the
  semantic layer, a guard checks it is read-only, it runs on Snowflake as a read-only role, and
  the bot replies with the result table and the SQL.
- **Why** ("Why are we losing deals to Rivalis?"): keyword search finds the relevant sales call
  notes, and the LLM summarises them, citing the note ids it used.

Example from the live bot (above): asked *"which region had the most revenue last quarter?"*, it
read "last quarter" as Q4 2017 (the data ends in December 2017) and answered West **$989,861**, with the generated
SQL in the reply so anyone can check the logic.

## Architecture

```mermaid
flowchart LR
    D[Maven CRM CSVs +<br/>synthetic leads & call notes] --> DBT[dbt Core<br/>staging → marts]
    DBT --> OSI[(OSI / Ossie<br/>metric document)]
    DBT --> SV1[SV_SALES<br/>tuned semantic view]
    OSI --> SV2[SV_SALES_OSSIE<br/>loaded from OSI]
    SV1 --> P[Prompt built from<br/>the semantic layer]
    OSI --> P
    P --> LLM[Free LLM<br/>gpt-oss-120b on Groq]
    LLM --> G[Read-only SQL guard]
    G --> SF[(Snowflake<br/>ANALYST role)]
    DBT --> N[Call-note search<br/>BM25 + filters]
    SF --> BOT[Slack bot]
    N --> BOT
    BOT <--> U((Employee))
    E[29 golden questions] -. score .-> LLM
```

| Layer | Tool | What it does here |
|---|---|---|
| Transform | dbt Core 1.12 | Staging, intermediate and mart models with data tests; exports metrics as an Apache Ossie (OSI) document |
| Semantic layer | Snowflake semantic views | `SV_SALES` (hand-tuned: synonyms, business rules, verified queries) and `SV_SALES_OSSIE` (loaded straight from the OSI document) |
| Text-to-SQL | Free LLM (Groq `openai/gpt-oss-120b`) | Stands in for Snowflake Cortex Analyst, which needs a card on a trial |
| Retrieval | BM25 keyword search | Stands in for Cortex Search over 17,207 call notes |
| Activation | Slack Bolt, Socket Mode | Bot runs locally, no public server needed |
| Quality | Automated evals | 29 golden questions scored by execution accuracy |

More detail: [architecture](docs/architecture.md) · [data model](docs/data-model.md) ·
[semantic layer](docs/semantic-layer.md) · [free analyst](docs/analyst.md) · [evals](docs/evals.md)

## Results

### Evals: what moved the score

Each golden question has hand-written SQL against the reporting marts. The LLM never sees those
marts, only the semantic layer, so the evals measure the semantic layer plus the model. The
grader compares result tables, not SQL text.

| Run | Prompt built from | Score | What changed |
|---|---|---|---|
| Baseline | OSI document only (like `SV_SALES_OSSIE`) | 26/29 (90%) | Failed both "what is today" traps and won-only days to close |
| Tuned | OSI + synonyms, rules, verified queries (like `SV_SALES`) | 28/29 (97%) | Stating "treat today as 2017-12-31" fixed both date traps |
| Tuned, after a bug fix | Same | **29/29 (100%)** | The prompt builder showed a per-deal fact as "Sum of days"; fixing the description fixed the last question |

| Baseline: 26/29 | Tuned: 28/29 |
|---|---|
| ![Eval report, baseline OSI-only prompt, 26 of 29](docs/images/eval-report-baseline.png) | ![Eval report, tuned prompt, 28 of 29](docs/images/eval-report.png) |

The tuned run above is 28/29. Its one failure (days to close a won deal) passed when re-run
after the prompt-builder fix, which is how the tuned score reached 29/29.

The 3 baseline failures are the interesting part. The data ends in December 2017, so "last
quarter" and "deals open more than 180 days" are wrong if the model uses today's real date.
Portable metric definitions can't carry that; it is business context, and it belongs in the
semantic layer.

### What I learned about OSI on a real Snowflake account

- **Snowflake's Ossie loader only attaches a metric to a table if its formula references declared
  fields.** dbt wrote `SUM(leads.converted_flag)`, a raw column; the loader treated it as a
  derived metric and failed. A small rewrite step
  ([`prepare_ossie_for_snowflake.py`](scripts/prepare_ossie_for_snowflake.py)) points formulas at
  declared measure names, and the view loads.
- **Metrics loaded from Ossie are view-level names.** In `SV_SALES_OSSIE` you query `revenue`, not
  `opportunities.revenue` as in the hand-written view. Small, but it breaks any client that assumes
  one naming scheme.
- **The open standard carries definitions well, context less so.** The OSI-only view answered 90%
  correctly; the last 10% needed synonyms, rules and an as-of date that OSI doesn't model today.

## Run it

### Locally, free, no accounts (DuckDB)

Requires Python 3.10+.

```bash
make setup     # virtualenv + dbt Core + DuckDB
# download the Maven CRM zip to data/crm_sales_opportunities.zip (see dbt/seeds/maven_crm/README.md)
make data      # unzip CSVs + generate synthetic leads and call notes
make build     # dbt seed + run + test on DuckDB (also writes the Ossie document)
make validate  # check the semantic layer against the marts
make evals     # golden SQL must score 100%; `make evals-demo` scores a flawed analyst
make test      # offline tests of the analyst, search and eval harness (fake LLM)
```

### With a Snowflake trial, a free LLM key and Slack ([setup](docs/setup-accounts.md))

```bash
make setup-step3                              # dbt-snowflake + Slack Bolt, creates .env
# run snowflake/01_setup.sql once in a Snowsight worksheet (guardrails, roles, database)
make sf-build sf-publish sf-check             # build on Snowflake, publish the Ossie view, check both views
make ask Q="What is our win rate by region?"  # one question from the terminal
make evals-llm PROFILE=ossie                  # baseline eval, then PROFILE=tuned
make bot                                      # Slack bot in Socket Mode
```

## Cost: how it stayed at $0

| Service | Free option | Guardrail |
|---|---|---|
| dbt | dbt Core, open source | Developed on DuckDB first |
| Snowflake | 30-day trial, no card | X-Small warehouse, 60 s auto-suspend, 20-credit resource monitor; trial suspends at the end |
| LLM | Groq free tier, no card | One eval run is about 50–70K tokens; generated SQL is saved so re-scoring is free |
| Slack | Free workspace | Bot runs locally in Socket Mode |

## What I'd do next

- **Switch on Cortex Analyst** (add a card to Snowflake) and score it on the same 29 questions
  against `SV_SALES`, for a three-way comparison: free LLM vs Cortex, baseline vs tuned.
- **Grow the golden set** with a held-out slice I never tune against, so 100% means more than
  "fits these 29 questions".
- **Query the semantic view directly** (`SELECT ... FROM SEMANTIC_VIEW(SV_SALES ...)`) instead of
  the tables, and compare the score.
- **Hybrid note search** with free local embeddings, and real call notes instead of templated
  synthetic ones.

Also built, not yet demoed in a client: a small read-only [MCP server](docs/mcp.md) so tools like
Claude Desktop can query the same semantic views.

## Repo layout

```
dbt/            staging, intermediate, marts, reporting marts, semantic view, tests
analyst/        free text-to-SQL + call-note search (stands in for Cortex)
bot/            Slack bot (Socket Mode) and app manifest
evals/          golden questions, frozen expected answers, scorer
snowflake/      trial setup: guardrails, roles, read-only ANALYST
scripts/        synthetic data, Ossie rewrite for Snowflake, semantic-view checks
mcp_server/     read-only MCP server for the semantic views
tests/          offline tests with a fake LLM server and a fake Snowflake
docs/           case study, plan, architecture, data model, setup
```

## Data

- **[Maven Analytics CRM Sales Opportunities](https://mavenanalytics.io/data-playground/crm-sales-opportunities)**:
  about 8,800 B2B opportunities across 85 accounts, 7 products and 35 sales agents, October 2016
  to December 2017. 4,238 won (about $10.0M), win rate 63%. The CSVs are not committed; `make data`
  reproduces everything from the downloaded zip.
- **Synthetic layer** ([script](scripts/generate_synthetic.py)): 14,080 leads that convert into
  those opportunities and 17,207 short call notes, so there is a full funnel and free text to
  search. Notes are generated from templates, so search results are realistic in shape but
  repetitive. All names, including competitors like "Rivalis", are made up.

## License

MIT
