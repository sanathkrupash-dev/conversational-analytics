# Data model

```mermaid
erDiagram
    dim_accounts ||--o{ fct_opportunities : "account_name"
    dim_products ||--o{ fct_opportunities : "product_name"
    dim_sales_agents ||--o{ fct_opportunities : "sales_agent"
    fct_leads |o--o| fct_opportunities : "opportunity_id"
    fct_opportunities ||--o{ fct_call_notes : "opportunity_id"
```

| Model | Grain | Key business fields |
|---|---|---|
| `fct_opportunities` | opportunity | deal_stage, close_value_usd, is_won, **is_new_logo_win**, days_to_close |
| `fct_leads` | lead | lead_source, is_converted, days_to_convert, outcome of the opportunity |
| `fct_call_notes` | call note | note_text plus filters (agent, region, account, product, stage) |
| `dim_accounts` | account | sector, revenue, employees, first_won_date, lifetime_value_usd |
| `dim_products` | product | series, list price |
| `dim_sales_agents` | agent | manager, regional office |

### Reporting marts (step 2)

Pre-aggregated tables for common questions. The eval answer key is written against these.

| Model | Grain | What it answers |
|---|---|---|
| `mart_pipeline` | open opportunity | pipeline value (list price), days in pipeline, age bucket |
| `mart_conversion_funnel` | lead source × region × lead month | leads → opportunities → won, conversion and win rates |
| `mart_new_logos` | account | who won each new customer, when, with which product and lead source |
| `mart_sales_performance` | agent × close quarter | won/lost, revenue, win rate, deal size, days to close; rolls up to manager and region |

Counts in the funnel and performance marts are additive. Rates are per row: after rolling
up, recompute them from the counts (averaging rates gives wrong answers).

The facts also carry 0/1 flags (`won_flag`, `open_flag`, `new_logo_flag`, ...) and
`won_value_usd` / `pipeline_value_usd`, so every semantic-layer metric is a plain `SUM`.

## Definitions

- **Win rate** = won / (won + lost) opportunities.
- **New logo** = an account's first won opportunity (`is_new_logo_win`).
- **Lead conversion rate** = leads with status Converted / all leads.
- **Pipeline value** = list price of open (Prospecting + Engaging) opportunities. Maven has no expected value for open deals, so list price is the proxy.

- **Today** = 2017-12-31 (`var('as_of_date')`), the last day of the data. Pipeline age and "last quarter" are measured from it.

These are the metrics in the semantic layer: see [semantic-layer.md](semantic-layer.md).
