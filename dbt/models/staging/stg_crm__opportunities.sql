select
    trim(opportunity_id)                         as opportunity_id,
    trim(sales_agent)                            as sales_agent,
    -- pipeline uses "GTXPro" while the product table uses "GTX Pro"
    case trim(product)
        when 'GTXPro' then 'GTX Pro'
        else trim(product)
    end                                          as product_name,
    nullif(trim(account), '')                    as account_name,
    trim(deal_stage)                             as deal_stage,
    engage_date,
    close_date,
    close_value                                  as close_value_usd
from {{ ref('sales_pipeline') }}
