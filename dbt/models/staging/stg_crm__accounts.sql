select
    trim(account)                                    as account_name,
    -- the source data spells "technology" as "technolgy"
    case lower(trim(sector))
        when 'technolgy' then 'technology'
        else lower(trim(sector))
    end                                              as sector,
    year_established,
    revenue * 1000000                                as annual_revenue_usd,  -- source is in USD millions
    employees                                        as employee_count,
    trim(office_location)                            as office_location,
    nullif(trim(subsidiary_of), '')                  as parent_account_name
from {{ ref('accounts') }}
