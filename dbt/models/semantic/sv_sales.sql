{#-
  Snowflake semantic view, built with the dbt_semantic_view package.
  Only built on Snowflake (see dbt_project.yml); DuckDB skips it.

  Two ways this project gets a semantic view into Snowflake:
    1. Portable: models/marts/_semantic_models.yml -> target/osi_document.json (Apache Ossie)
       -> macros/publish_semantic_view.sql  => SV_SALES_OSSIE
    2. Snowflake-native (this file)           => SV_SALES
  Same tables, metric names and formulas as (1). This one adds what text-to-SQL uses
  and Ossie 0.1.1 cannot carry yet: synonyms, SQL instructions and verified queries.
  scripts/validate_semantic_layer.py checks that the metric names in both stay in sync.

  Verified queries must NOT repeat questions from evals/golden_questions.yml, or the
  evals would be testing memorised answers. The validator checks that too.
-#}
{{ config(materialized='semantic_view') }}

TABLES (
  opportunities AS {{ ref('fct_opportunities') }}
    PRIMARY KEY (opportunity_id)
    WITH SYNONYMS = ('deals', 'opps', 'sales opportunities')
    COMMENT = 'One row per sales deal, from prospecting to won or lost. Open deals are Prospecting or Engaging.',
  leads AS {{ ref('fct_leads') }}
    PRIMARY KEY (lead_id)
    WITH SYNONYMS = ('prospects', 'inbound leads', 'marketing leads')
    COMMENT = 'One row per lead. A converted lead became an opportunity; its outcome is carried on the lead.',
  sales_agents AS {{ ref('dim_sales_agents') }}
    PRIMARY KEY (sales_agent)
    WITH SYNONYMS = ('reps', 'sales reps', 'sellers', 'account executives')
    COMMENT = 'Sales agents with their manager and regional office.',
  products AS {{ ref('dim_products') }}
    PRIMARY KEY (product_name)
    COMMENT = 'Products sold, grouped into series GTX, MG and GTK.',
  accounts AS {{ ref('dim_accounts') }}
    PRIMARY KEY (account_name)
    WITH SYNONYMS = ('customers', 'companies', 'logos', 'clients')
    COMMENT = 'Customer and prospect companies.'
)

RELATIONSHIPS (
  opportunities_to_sales_agents AS opportunities (sales_agent) REFERENCES sales_agents,
  opportunities_to_products     AS opportunities (product_name) REFERENCES products,
  opportunities_to_accounts     AS opportunities (account_name) REFERENCES accounts
)

FACTS (
  opportunities.won_value_usd AS won_value_usd
    COMMENT = 'Close value of the deal in USD if won, else 0.',
  opportunities.pipeline_value_usd AS pipeline_value_usd
    COMMENT = 'List price of the product if the deal is open, else 0.',
  opportunities.days_to_close AS days_to_close
    COMMENT = 'Days from engage date to close date for this deal. One value per closed deal (won or lost); null for open deals.',
  opportunities.won_flag AS won_flag,
  opportunities.lost_flag AS lost_flag,
  opportunities.closed_flag AS closed_flag,
  opportunities.open_flag AS open_flag,
  opportunities.new_logo_flag AS new_logo_flag,
  leads.converted_flag AS converted_flag,
  leads.lead_won_flag AS won_flag,
  leads.lead_new_logo_flag AS new_logo_flag
)

DIMENSIONS (
  opportunities.opportunity_id AS opportunity_id,
  opportunities.deal_stage AS deal_stage
    WITH SYNONYMS = ('stage', 'deal status', 'pipeline stage')
    COMMENT = 'Prospecting, Engaging, Won or Lost.',
  opportunities.close_date AS close_date
    WITH SYNONYMS = ('won date', 'closed date')
    COMMENT = 'Date the deal was won or lost. Null for open deals.',
  opportunities.engage_date AS engage_date
    COMMENT = 'Date the agent first engaged the prospect. Null for Prospecting deals.',
  opportunities.sales_agent AS sales_agent
    WITH SYNONYMS = ('rep', 'sales rep', 'seller')
    COMMENT = 'Sales agent who owns the deal.',
  opportunities.account_name AS account_name
    WITH SYNONYMS = ('customer', 'company', 'client')
    COMMENT = 'Account on the deal. Often null for early-stage deals.',
  opportunities.product_name AS product_name
    WITH SYNONYMS = ('product')
    COMMENT = 'Product on the deal.',
  leads.lead_id AS lead_id,
  leads.lead_source AS lead_source
    WITH SYNONYMS = ('channel', 'source', 'marketing channel')
    COMMENT = 'Channel the lead came from: Inbound - Website, Outbound - SDR, Referral, Event / Trade Show, Partner, Paid Search, Webinar.',
  leads.lead_status AS lead_status
    COMMENT = 'Converted, Open, Nurturing or Disqualified.',
  leads.created_date AS created_date
    WITH SYNONYMS = ('lead date', 'lead created date')
    COMMENT = 'Date the lead was created.',
  leads.lead_owner AS sales_agent
    COMMENT = 'Sales agent the lead is assigned to.',
  leads.lead_region AS regional_office
    COMMENT = 'Regional office of the agent the lead is assigned to.',
  sales_agents.manager AS manager
    WITH SYNONYMS = ('sales manager', 'team lead', 'team')
    COMMENT = 'Sales manager the agent reports to.',
  sales_agents.regional_office AS regional_office
    WITH SYNONYMS = ('region', 'office', 'territory')
    COMMENT = 'Regional office: Central, East or West.',
  products.product_series AS product_series
    WITH SYNONYMS = ('series', 'product line')
    COMMENT = 'Product series: GTX, MG or GTK.',
  accounts.sector AS sector
    WITH SYNONYMS = ('industry', 'vertical')
    COMMENT = 'Industry sector of the account.',
  accounts.office_location AS office_location
    WITH SYNONYMS = ('country', 'hq country')
    COMMENT = 'Country of the account head office.'
)

METRICS (
  opportunities.opportunities AS COUNT(opportunities.opportunity_id)
    WITH SYNONYMS = ('number of deals', 'deal count')
    COMMENT = 'Number of opportunities in any stage.',
  opportunities.won_deals AS SUM(opportunities.won_flag)
    WITH SYNONYMS = ('deals won', 'wins')
    COMMENT = 'Number of deals won.',
  opportunities.lost_deals AS SUM(opportunities.lost_flag)
    WITH SYNONYMS = ('deals lost', 'losses')
    COMMENT = 'Number of deals lost.',
  opportunities.closed_deals AS SUM(opportunities.closed_flag)
    COMMENT = 'Won plus lost deals.',
  opportunities.revenue AS SUM(opportunities.won_value_usd)
    WITH SYNONYMS = ('bookings', 'sales', 'closed won revenue', 'won value')
    COMMENT = 'Total close value of won deals, in USD.',
  opportunities.new_logos AS SUM(opportunities.new_logo_flag)
    WITH SYNONYMS = ('new customers', 'new accounts won', 'net new logos')
    COMMENT = 'New customers won, counted on the account''s first won deal.',
  opportunities.open_opportunities AS SUM(opportunities.open_flag)
    WITH SYNONYMS = ('open deals', 'deals in pipeline')
    COMMENT = 'Deals still in Prospecting or Engaging.',
  opportunities.pipeline_value AS SUM(opportunities.pipeline_value_usd)
    WITH SYNONYMS = ('pipeline', 'open pipeline value')
    COMMENT = 'List price of open deals, in USD. Maven has no expected value for open deals.',
  opportunities.total_days_to_close AS SUM(opportunities.days_to_close)
    COMMENT = 'Sum of days to close over closed deals. Helper for average days to close.',
  opportunities.win_rate AS SUM(opportunities.won_flag) / NULLIF(SUM(opportunities.closed_flag), 0)
    WITH SYNONYMS = ('close rate', 'win percentage')
    COMMENT = 'Won deals divided by closed (won plus lost) deals. Open deals are excluded.',
  opportunities.avg_deal_size AS SUM(opportunities.won_value_usd) / NULLIF(SUM(opportunities.won_flag), 0)
    WITH SYNONYMS = ('average deal size', 'average deal value', 'ACV')
    COMMENT = 'Revenue divided by won deals, in USD.',
  opportunities.avg_days_to_close AS SUM(opportunities.days_to_close) / NULLIF(SUM(opportunities.closed_flag), 0)
    WITH SYNONYMS = ('sales cycle', 'average sales cycle length', 'time to close')
    COMMENT = 'Average days from engage to close, over closed deals.',
  leads.leads AS COUNT(leads.lead_id)
    WITH SYNONYMS = ('number of leads', 'lead volume')
    COMMENT = 'Number of leads created.',
  leads.converted_leads AS SUM(leads.converted_flag)
    COMMENT = 'Leads that became an opportunity.',
  leads.leads_won AS SUM(leads.lead_won_flag)
    COMMENT = 'Leads whose opportunity was won.',
  leads.lead_new_logos AS SUM(leads.lead_new_logo_flag)
    WITH SYNONYMS = ('new logos by lead source', 'new customers from leads')
    COMMENT = 'Leads whose opportunity was the account''s first win. Use to split new logos by lead source.',
  leads.lead_conversion_rate AS SUM(leads.converted_flag) / NULLIF(COUNT(leads.lead_id), 0)
    WITH SYNONYMS = ('conversion rate', 'lead to opportunity rate')
    COMMENT = 'Converted leads divided by all leads.',
  leads.lead_to_win_rate AS SUM(leads.lead_won_flag) / NULLIF(COUNT(leads.lead_id), 0)
    WITH SYNONYMS = ('lead to close rate', 'end to end conversion')
    COMMENT = 'Leads whose opportunity was won, divided by all leads.'
)

COMMENT = 'Sales pipeline, lead funnel and new logos for the Maven CRM dataset (Oct 2016 to Dec 2017).'

AI_SQL_GENERATION 'The data covers October 2016 to December 2017. Treat "today" as 2017-12-31, so "this year" is 2017 and "last quarter" is Q4 2017. Win rate always excludes open deals. Pipeline means open deals only (Prospecting or Engaging) and pipeline value is list price. A new logo is an account''s first won deal. Quarters are calendar quarters. Round money to whole dollars and rates to one decimal place as percentages.'

AI_VERIFIED_QUERIES (
  revenue_by_product_series AS (
    QUESTION 'What is total revenue by product series?'
    ONBOARDING_QUESTION TRUE
    SQL 'SELECT p.product_series, SUM(o.won_value_usd) AS revenue FROM __opportunities AS o JOIN __products AS p ON o.product_name = p.product_name GROUP BY p.product_series ORDER BY revenue DESC'
  ),
  open_deals_by_stage AS (
    QUESTION 'How many open deals are in each stage?'
    ONBOARDING_QUESTION TRUE
    SQL 'SELECT deal_stage, SUM(open_flag) AS open_opportunities FROM __opportunities WHERE open_flag = 1 GROUP BY deal_stage'
  ),
  monthly_leads_2017 AS (
    QUESTION 'How many leads did we create each month in 2017?'
    SQL 'SELECT DATE_TRUNC(''MONTH'', created_date) AS month, COUNT(lead_id) AS leads FROM __leads WHERE created_date >= ''2017-01-01'' AND created_date < ''2018-01-01'' GROUP BY 1 ORDER BY 1'
  )
)
