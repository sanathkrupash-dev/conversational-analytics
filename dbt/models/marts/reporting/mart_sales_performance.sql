-- Closed-deal performance per sales agent per quarter (quarter of close date),
-- with manager and region so it rolls up to team and region level.
-- Additive columns (counts, sums) roll up safely; recompute rates and averages from them.
with closed as (
    select * from {{ ref('fct_opportunities') }}
    where is_closed
)

select
    sales_agent,
    manager,
    regional_office,
    cast({{ dbt.date_trunc('quarter', 'close_date') }} as date)        as close_quarter,
    count(*)                                                           as closed_deals,
    sum(case when is_won then 1 else 0 end)                            as won_deals,
    sum(case when not is_won then 1 else 0 end)                        as lost_deals,
    sum(case when is_new_logo_win then 1 else 0 end)                   as new_logo_wins,
    sum(case when is_won then close_value_usd else 0 end)              as revenue_usd,
    sum(days_to_close)                                                 as total_days_to_close,
    {{ safe_ratio("sum(case when is_won then 1 else 0 end)", "count(*)") }} as win_rate,
    {{ safe_ratio("sum(case when is_won then close_value_usd else 0 end)",
                  "sum(case when is_won then 1 else 0 end)") }}        as avg_deal_size_usd,
    {{ safe_ratio("sum(days_to_close)", "count(*)") }}                 as avg_days_to_close
from closed
group by 1, 2, 3, 4
