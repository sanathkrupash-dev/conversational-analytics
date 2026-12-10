select
    note_id,
    opportunity_id,
    call_date,
    sales_agent,
    contact_name,
    note_text
from {{ ref('call_notes') }}
