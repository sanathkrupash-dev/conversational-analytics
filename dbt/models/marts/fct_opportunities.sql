select
    o.opportunity_id,
    o.sales_agent,
    t.manager,
    t.regional_office,
    o.product_name,
    p.product_series,
    p.list_price_usd,
    o.account_name,
    a.sector,
    o.deal_stage,
    o.engage_date,
    o.close_date,
    o.close_value_usd,
    o.is_closed,
    o.is_won,
    o.is_new_logo_win,
    o.days_to_close,
    -- 0/1 flags and values so semantic-layer metrics are plain SUMs over one column
    -- (keeps the Apache Ossie export simple and portable).
    case when o.is_won then 1 else 0 end                         as won_flag,
    case when o.deal_stage = 'Lost' then 1 else 0 end            as lost_flag,
    case when o.is_closed then 1 else 0 end                      as closed_flag,
    case when o.is_closed then 0 else 1 end                      as open_flag,
    case when o.is_new_logo_win then 1 else 0 end                as new_logo_flag,
    case when o.is_won then o.close_value_usd else 0 end         as won_value_usd,
    case when o.is_closed then 0 else p.list_price_usd end       as pipeline_value_usd
from {{ ref('int_opportunities_enriched') }} o
left join {{ ref('stg_crm__sales_teams') }} t on o.sales_agent = t.sales_agent
left join {{ ref('stg_crm__products') }}    p on o.product_name = p.product_name
left join {{ ref('stg_crm__accounts') }}    a on o.account_name = a.account_name
