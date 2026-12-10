select
    lead_id,
    created_date,
    lead_source,
    nullif(trim(company_name), '')    as company_name,
    nullif(trim(sector), '')          as prospect_sector,
    contact_name,
    contact_title,
    assigned_agent                    as sales_agent,
    lead_status,
    converted_date,
    nullif(trim(opportunity_id), '')  as opportunity_id
from {{ ref('leads') }}
