-- The funnel mart must account for every lead and every converted lead exactly once.
with funnel as (
    select sum(leads) as leads, sum(opportunities) as opps, sum(won_deals) as won
    from {{ ref('mart_conversion_funnel') }}
),
source as (
    select
        count(*) as leads,
        sum(case when is_converted then 1 else 0 end) as opps,
        sum(case when is_won then 1 else 0 end) as won
    from {{ ref('fct_leads') }}
)
select * from funnel, source
where funnel.leads <> source.leads or funnel.opps <> source.opps or funnel.won <> source.won
