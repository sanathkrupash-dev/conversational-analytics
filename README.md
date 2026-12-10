# Conversational Analytics

Ask sales questions in Slack, get answers from governed data.

A learning prototype that takes a B2B sales dataset from raw CSVs to a Slack bot:
**dbt** models the data, **Snowflake semantic views** define the business metrics
(written to the **OSI / Apache Ossie** open standard), **Cortex Analyst** turns
questions into SQL, **Cortex Search** finds relevant call notes, and **Slack** is
where people ask.

> "How many new logos did we win last quarter in the West region?"
> "What's our lead-to-win conversion rate by lead source?"
> "Why are we losing deals to Rivalis?"

## Architecture

```mermaid
flowchart LR
    D[Maven CRM +<br/>synthetic leads & notes] --> DBT[dbt Core]
    DBT --> SV[Snowflake<br/>semantic view]
    DBT --> CS[Cortex Search]
    OSI[(OSI metric<br/>definitions)] -.-> SV
    SV --> CA[Cortex Analyst]
    CA --> BOT[Slack bot]
    CS --> BOT
    BOT <--> U((Employee))
```

Details: [architecture](docs/architecture.md) · [data model](docs/data-model.md) · [semantic layer](docs/semantic-layer.md) · [evals](docs/evals.md)

## Status

| Step | What | Status |
|---|---|---|
| 1 | Repo, data, dbt on DuckDB, accounts | Done |
| 2 | dbt marts, OSI metrics, semantic view definitions, automated evals | Done (local) |
| 3 | Snowflake, Cortex Analyst + Cortex Search behind a Slack bot, evals on Cortex | Planned |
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
evals/                   golden questions, expected answers, scorer
docs/                    plan, architecture, data model, account setup
```

## Data

- **[Maven Analytics CRM Sales Opportunities](https://mavenanalytics.io/data-playground/crm-sales-opportunities)**: about 8,800 B2B opportunities across 85 accounts, 7 products and 35 sales agents.
- Covers deals engaged October 2016 to closed December 2017: 4,238 won (about $10.0M), 2,473 lost, 2,089 still open; win rate 63%. Every one of the 85 accounts has at least one win, so all 85 count as new logos over the period.
- **Synthetic layer** ([script](scripts/generate_synthetic.py)): 14,080 leads that convert into those opportunities (plus unconverted ones), and 17,207 short call notes (1 to 3 per deal), so there is a full funnel and free text to search. All names are made up.

## Cost

Built to cost nothing: dbt Core and DuckDB are open source, Slack is a free workspace with
the bot running locally, and Snowflake is a 30-day trial with guardrails
([docs/setup-accounts.md](docs/setup-accounts.md)).

## License

MIT
