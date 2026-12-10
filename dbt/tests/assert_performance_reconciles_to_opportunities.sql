-- Rep performance must add up to the same won deals and revenue as the opportunity fact.
with perf as (
    select sum(won_deals) as won, sum(lost_deals) as lost, round(sum(revenue_usd), 2) as revenue
    from {{ ref('mart_sales_performance') }}
),
source as (
    select
        sum(case when is_won then 1 else 0 end) as won,
        sum(case when deal_stage = 'Lost' then 1 else 0 end) as lost,
        round(sum(case when is_won then close_value_usd else 0 end), 2) as revenue
    from {{ ref('fct_opportunities') }}
)
select * from perf, source
where perf.won <> source.won or perf.lost <> source.lost or perf.revenue <> source.revenue
