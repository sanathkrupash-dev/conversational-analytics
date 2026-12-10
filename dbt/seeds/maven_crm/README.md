# Maven Analytics: CRM Sales Opportunities

The CSVs are not committed. To get them:

1. Download the zip from the [Maven Analytics Data Playground](https://mavenanalytics.io/data-playground/crm-sales-opportunities) (free).
2. Save it as `data/crm_sales_opportunities.zip`.
3. Run `make data`. That unzips these files here and generates the synthetic layer:

| File | Rows (approx.) | Grain |
|---|---|---|
| `accounts.csv` | 85 | customer company |
| `products.csv` | 7 | product |
| `sales_teams.csv` | 35 | sales agent |
| `sales_pipeline.csv` | 8,800 | opportunity |
| `data_dictionary.csv` | n/a | field descriptions (not loaded) |

Known quirks, fixed in staging: the pipeline spells the product `GTXPro` while the
product table says `GTX Pro`, and the sector `technology` is spelled `technolgy`.
