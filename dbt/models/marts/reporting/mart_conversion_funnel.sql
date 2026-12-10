-- Lead -> opportunity -> won funnel, by lead source, region and the month the lead was created.
-- Counts are additive, so any roll-up (by source, by quarter, overall) stays correct.
-- Recompute rates from the counts after rolling up; never average the rate columns.
with leads as (
    select * from {{ ref('fct_leads') }}
)

select
    lead_source,
    regional_office,
    cast({{ dbt.date_trunc('month', 'created_date') }} as date)        as lead_created_month,
    count(*)                                                           as leads,
    sum(case when is_converted then 1 else 0 end)                      as opportunities,
    sum(case when opportunity_stage = 'Won' then 1 else 0 end)         as won_deals,
    sum(case when opportunity_stage = 'Lost' then 1 else 0 end)        as lost_deals,
    sum(case when opportunity_stage in ('Prospecting', 'Engaging') then 1 else 0 end) as open_opportunities,
    sum(case when is_new_logo_win then 1 else 0 end)                   as new_logo_wins,
    sum(case when opportunity_stage = 'Won' then close_value_usd else 0 end) as won_value_usd,
    {{ safe_ratio("sum(case when is_converted then 1 else 0 end)", "count(*)") }} as lead_conversion_rate,
    {{ safe_ratio("sum(case when opportunity_stage = 'Won' then 1 else 0 end)",
                  "sum(case when opportunity_stage in ('Won', 'Lost') then 1 else 0 end)") }} as win_rate,
    {{ safe_ratio("sum(case when opportunity_stage = 'Won' then 1 else 0 end)", "count(*)") }} as lead_to_win_rate
from leads
group by 1, 2, 3
