with accounts as (
    select * from {{ ref('stg_crm__accounts') }}
),

wins as (
    select
        account_name,
        min(case when is_won then close_date end)  as first_won_date,
        sum(case when is_won then 1 else 0 end)    as won_deals,
        sum(case when is_won then close_value_usd else 0 end) as lifetime_value_usd
    from {{ ref('int_opportunities_enriched') }}
    group by 1
)

select
    a.account_name,
    a.sector,
    a.year_established,
    a.annual_revenue_usd,
    a.employee_count,
    a.office_location,
    a.parent_account_name,
    w.first_won_date,
    coalesce(w.won_deals, 0)            as won_deals,
    coalesce(w.lifetime_value_usd, 0)   as lifetime_value_usd,
    w.first_won_date is not null        as is_customer
from accounts a
left join wins w on a.account_name = w.account_name
