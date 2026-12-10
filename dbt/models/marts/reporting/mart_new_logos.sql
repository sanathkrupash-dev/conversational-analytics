-- One row per new logo: the first won deal with each account, with who won it and how.
with first_wins as (
    select * from {{ ref('fct_opportunities') }}
    where is_new_logo_win
),

lead_source as (
    select opportunity_id, lead_source, created_date as lead_created_date
    from {{ ref('fct_leads') }}
    where opportunity_id is not null
)

select
    f.account_name,
    f.sector,
    f.opportunity_id,
    f.close_date                                                     as first_won_date,
    cast({{ dbt.date_trunc('month', 'f.close_date') }} as date)      as first_won_month,
    cast({{ dbt.date_trunc('quarter', 'f.close_date') }} as date)    as first_won_quarter,
    f.sales_agent,
    f.manager,
    f.regional_office,
    f.product_name,
    f.product_series,
    f.close_value_usd                                                as first_deal_value_usd,
    f.days_to_close,
    l.lead_source,
    l.lead_created_date
from first_wins f
left join lead_source l on f.opportunity_id = l.opportunity_id
