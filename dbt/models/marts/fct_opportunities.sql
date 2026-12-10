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
    o.days_to_close
from {{ ref('int_opportunities_enriched') }} o
left join {{ ref('stg_crm__sales_teams') }} t on o.sales_agent = t.sales_agent
left join {{ ref('stg_crm__products') }}    p on o.product_name = p.product_name
left join {{ ref('stg_crm__accounts') }}    a on o.account_name = a.account_name
