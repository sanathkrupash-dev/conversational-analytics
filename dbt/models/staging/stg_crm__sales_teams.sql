select
    trim(sales_agent)      as sales_agent,
    trim(manager)          as manager,
    trim(regional_office)  as regional_office
from {{ ref('sales_teams') }}
