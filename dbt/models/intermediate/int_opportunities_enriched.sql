-- Adds deal-level flags and the "new logo" definition:
-- a won opportunity is a new logo win if it is the account's first won deal.
with opps as (
    select * from {{ ref('stg_crm__opportunities') }}
),

first_win as (
    select
        account_name,
        min(close_date) as first_won_date
    from opps
    where deal_stage = 'Won' and account_name is not null
    group by 1
),

ranked as (
    select
        opps.*,
        row_number() over (
            partition by opps.account_name, opps.deal_stage
            order by opps.close_date, opps.opportunity_id
        ) as stage_seq
    from opps
)

select
    r.opportunity_id,
    r.sales_agent,
    r.product_name,
    r.account_name,
    r.deal_stage,
    r.engage_date,
    r.close_date,
    r.close_value_usd,
    r.deal_stage in ('Won', 'Lost')                              as is_closed,
    r.deal_stage = 'Won'                                         as is_won,
    case
        when r.deal_stage = 'Won' and r.account_name is not null
             and r.close_date = fw.first_won_date and r.stage_seq = 1
        then true else false
    end                                                          as is_new_logo_win,
    case
        when r.deal_stage in ('Won', 'Lost')
        then {{ dbt.datediff('r.engage_date', 'r.close_date', 'day') }}
    end                                                          as days_to_close
from ranked r
left join first_win fw on r.account_name = fw.account_name
