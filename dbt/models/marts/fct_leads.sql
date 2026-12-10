-- One row per lead, with the outcome of its opportunity (if it converted).
select
    l.lead_id,
    l.created_date,
    l.lead_source,
    l.company_name,
    coalesce(a.sector, l.prospect_sector)       as sector,
    l.contact_name,
    l.contact_title,
    l.sales_agent,
    t.regional_office,
    l.lead_status,
    l.lead_status = 'Converted'                 as is_converted,
    l.converted_date,
    case when l.converted_date is not null
         then {{ dbt.datediff('l.created_date', 'l.converted_date', 'day') }}
    end                                         as days_to_convert,
    l.opportunity_id,
    o.deal_stage                                as opportunity_stage,
    coalesce(o.is_won, false)                   as is_won,
    coalesce(o.is_new_logo_win, false)          as is_new_logo_win,
    o.close_value_usd,
    case when l.lead_status = 'Converted' then 1 else 0 end      as converted_flag,
    case when o.is_won then 1 else 0 end                         as won_flag,
    case when o.is_new_logo_win then 1 else 0 end                as new_logo_flag
from {{ ref('stg_synthetic__leads') }} l
left join {{ ref('int_opportunities_enriched') }} o on l.opportunity_id = o.opportunity_id
left join {{ ref('stg_crm__accounts') }} a on l.company_name = a.account_name
left join {{ ref('stg_crm__sales_teams') }} t on l.sales_agent = t.sales_agent
