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

## Definitions

- **Win rate** = won / (won + lost) opportunities.
- **New logo** = an account's first won opportunity (`is_new_logo_win`).
- **Lead conversion rate** = leads with status Converted / all leads.
- **Pipeline value** = list price of open (Prospecting + Engaging) opportunities. Maven has no expected value for open deals, so list price is the proxy.

These become the metrics in the semantic view and the OSI YAML in step 2.
