-- Optional: look at the two semantic views by hand in a Snowsight worksheet after
-- `make sf-build sf-publish`. `make sf-check` runs the same ideas automatically.
-- None of this needs Cortex: semantic views are ordinary SQL objects.

use role ANALYST;
use warehouse TRANSFORM_XS;
use database CONVO_ANALYTICS;

show semantic views in database CONVO_ANALYTICS;

-- What each view defines: tables, relationships, dimensions, metrics, synonyms, comments.
describe semantic view SEMANTIC.SV_SALES;
describe semantic view SEMANTIC.SV_SALES_OSSIE;   -- built from the Apache Ossie document

-- The DDL Snowflake stored (compare it with dbt/models/semantic/sv_sales.sql).
select get_ddl('semantic_view', 'SEMANTIC.SV_SALES');

-- Query a metric by name: the semantic view writes the joins and the aggregation.
select * from semantic_view(
  SEMANTIC.SV_SALES
  dimensions sales_agents.regional_office
  metrics opportunities.revenue, opportunities.win_rate
)
order by revenue desc;

-- Same question in standard SQL form (GA March 2026): metrics are wrapped in AGG().
select regional_office, agg(revenue) as revenue, agg(win_rate) as win_rate
from SEMANTIC.SV_SALES
group by regional_office
order by revenue desc;

-- The portable Ossie view should give identical numbers.
select * from semantic_view(
  SEMANTIC.SV_SALES_OSSIE
  dimensions sales_agents.regional_office
  metrics opportunities.revenue, opportunities.win_rate
)
order by revenue desc;

-- Credits used so far (can lag by a few hours). Needs ACCOUNTADMIN.
use role accountadmin;
select warehouse_name, sum(credits_used) as credits
from snowflake.account_usage.warehouse_metering_history
group by 1;
