-- Open pipeline: one row per open opportunity (Prospecting or Engaging).
-- Maven has no expected value for open deals, so pipeline value = product list price.
-- "Today" for ageing is the dataset's last day (var as_of_date), not the real date.
with opps as (
    select * from {{ ref('fct_opportunities') }}
    where not is_closed
)

select
    opportunity_id,
    sales_agent,
    manager,
    regional_office,
    product_name,
    product_series,
    account_name,
    sector,
    deal_stage,
    engage_date,
    cast('{{ var("as_of_date") }}' as date)               as as_of_date,
    list_price_usd                                        as pipeline_value_usd,
    case when engage_date is not null
         then {{ dbt.datediff('engage_date', "cast('" ~ var('as_of_date') ~ "' as date)", 'day') }}
    end                                                   as days_in_pipeline,
    case
        when engage_date is null then 'Not engaged yet'
        when {{ dbt.datediff('engage_date', "cast('" ~ var('as_of_date') ~ "' as date)", 'day') }} <= 90 then '0-90 days'
        when {{ dbt.datediff('engage_date', "cast('" ~ var('as_of_date') ~ "' as date)", 'day') }} <= 180 then '91-180 days'
        else 'Over 180 days'
    end                                                   as pipeline_age_bucket,
    account_name is null                                  as is_account_unknown
from opps
