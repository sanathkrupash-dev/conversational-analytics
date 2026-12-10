# Semantic layer: dbt, Apache Ossie and Snowflake semantic views

The semantic layer is where business words get one exact meaning. "Win rate" is won
deals divided by closed deals, not by all deals. "New logo" is an account's first win.
The text-to-SQL model reads these definitions to turn a question into correct SQL (a free LLM
in this project, see [analyst.md](analyst.md); Cortex Analyst would read them the same way).

## One definition, two ways into Snowflake

```mermaid
flowchart LR
    Y["dbt semantic models + metrics<br/>models/marts/_semantic_models.yml"] -- "dbt parse / build" --> O[("Apache Ossie document<br/>target/osi_document.json<br/>spec 0.1.1")]
    O -- "publish_semantic_view macro<br/>SYSTEM$CREATE_SEMANTIC_VIEW_FROM_OSSIE_YAML" --> A["SV_SALES_OSSIE<br/>portable baseline"]
    D["models/semantic/sv_sales.sql<br/>dbt_semantic_view package"] -- "dbt build --target snowflake" --> B["SV_SALES<br/>+ synonyms, instructions,<br/>verified queries"]
    V["scripts/validate_semantic_layer.py"] -. "same metric names" .- O
    V -.- D
```

**1. Portable path (Apache Ossie).** The metrics are written once in dbt's semantic layer
YAML ([`_semantic_models.yml`](../dbt/models/marts/_semantic_models.yml)). dbt Core 1.12
turns that into an [Apache Ossie](https://github.com/apache/ossie) (formerly OSI, Open
Semantic Interchange) document on every `dbt parse`. Ossie is a vendor-neutral format, so the
same document can feed Snowflake, BI tools or other AI agents. In step 3 the
[`publish_semantic_view`](../dbt/macros/publish_semantic_view.sql) macro loads it into
Snowflake as `SV_SALES_OSSIE`.

**2. Snowflake-native path ([`sv_sales.sql`](../dbt/models/semantic/sv_sales.sql)).** The
same tables and formulas written as a Snowflake semantic view with the
[`dbt_semantic_view`](https://github.com/Snowflake-Labs/dbt_semantic_view) package. It adds what
a text-to-SQL model needs and Ossie 0.1.1 can't carry yet:
synonyms ("bookings" means revenue), instructions ("today is 2017-12-31", "win rate excludes
open deals") and verified queries.

Why both? The first is the standards story and the source of truth. The second is what
makes text-to-SQL accurate. The free analyst builds its `tuned` prompt from it. Having both also gives the evals a real experiment: how much do
synonyms and instructions improve accuracy? (see [evals.md](evals.md)).

The cost of two definitions is drift. `make validate` fails if the metric names differ.

## What's in it

| Logical table | dbt model | Grain |
|---|---|---|
| opportunities | `fct_opportunities` | deal |
| leads | `fct_leads` | lead |
| sales_agents | `dim_sales_agents` | agent (manager, regional office) |
| products | `dim_products` | product (series) |
| accounts | `dim_accounts` | account (sector, country) |

Relationships: opportunities → sales_agents, products, accounts. Leads carry their own agent
and region and the outcome of their opportunity, so they need no join.

| Metric | Formula |
|---|---|
| revenue | sum of close value of won deals |
| won_deals, lost_deals, closed_deals, opportunities | counts |
| win_rate | won / closed (open deals excluded) |
| avg_deal_size | revenue / won deals |
| avg_days_to_close | days engage to close / closed deals |
| new_logos | first won deal per account |
| open_opportunities, pipeline_value | open deals; list price as value (Maven has no expected value) |
| leads, converted_leads, leads_won, lead_new_logos | lead counts |
| lead_conversion_rate | converted / leads |
| lead_to_win_rate | won / leads |

## Lessons from making the Ossie export loadable

These came from inspecting `target/osi_document.json` and Snowflake's
[Ossie quickstart](https://www.snowflake.com/en/developers/guides/getting-started-with-dbt-and-semantic-views-using-apache-ossie/):

- **Measures are plain columns.** A measure like `sum(case when is_won then close_value_usd end)`
  is exported unqualified (`SUM(case when is_won ...)`), which is ambiguous when two tables
  have an `is_won` column. So the facts carry ready-made 0/1 flags and values
  (`won_flag`, `won_value_usd`, `pipeline_value_usd`) and every measure is a `SUM` of one
  column, exported as `SUM(opportunities.won_value_usd)`.
- **Watch for invented joins.** With `sales_agent` as a foreign entity on both leads and
  opportunities, the export added a leads → opportunities relationship on `sales_agent`, a
  many-to-many join that would multiply numbers. Leads now carry agent and region as plain
  dimensions instead.
- **Name entities after their key column**, keep metric filters off joined tables, and avoid
  cumulative metrics: Snowflake's loader rejects the rest (per the quickstart).
- **Metric formulas must reference declared fields, not raw columns** (found on the trial with
  `make sf-diagnose`). Ossie metrics sit at model level, so Snowflake's loader attaches a metric
  to a table only when its formula names a field of that dataset. dbt writes
  `SUM(leads.converted_flag)`, but the declared field is the measure `converted_lead_count`
  (expression `converted_flag`), so the loader made it a "derived" metric and failed with
  *Unsupported expression in the definition of derived metric*. Only the `COUNT`-style metrics on
  `opportunity_id` and `lead_id` (real fields) loaded.
  [`prepare_ossie_for_snowflake.py`](../scripts/prepare_ossie_for_snowflake.py) rewrites the
  formulas to `SUM(leads.converted_lead_count)` before publishing; same numbers, and it loads.
- **In the Ossie view, metrics have no table prefix.** `SV_SALES` exposes `opportunities.revenue`;
  `SV_SALES_OSSIE` exposes view-level `revenue`, because Ossie metrics are model-level. Dimensions
  keep their table prefix in both (`sales_agents.regional_office`), and standard SQL
  (`AGG(revenue)`) works the same on both.
- **Snowflake accepts Ossie spec 0.1.1**, which is what dbt-core 1.12 writes. Converters
  built from `apache/ossie` main emit a newer draft that Snowflake rejects.

## Checking it locally

`make validate` runs [`scripts/validate_semantic_layer.py`](../scripts/validate_semantic_layer.py)
on DuckDB, with no Snowflake account:

1. Ossie spec version, relationships point at primary keys, metrics use real columns.
2. Every Ossie metric expression is computed on DuckDB and matched with the same number from the reporting marts.
3. `sv_sales.sql` and the Ossie document define the same metrics.
4. Verified queries don't repeat eval questions.
5. After the Snowflake rewrite, every metric formula references declared fields.

**On Snowflake** (`make sf-check`, after `make sf-build sf-publish`): both views exist, every
metric queried through each view equals the marts, a grouped query works in both the
`SEMANTIC_VIEW()` and standard SQL forms, and the bot's `ANALYST` role is read-only. `SV_SALES`
passed all of these on the trial on 2026-12-10.
