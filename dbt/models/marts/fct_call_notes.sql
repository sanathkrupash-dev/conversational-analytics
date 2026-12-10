-- Unstructured text for call-note search (analyst/note_search.py), with the attributes it can filter on.
select
    n.note_id,
    n.opportunity_id,
    n.call_date,
    n.sales_agent,
    o.regional_office,
    o.account_name,
    o.product_name,
    o.deal_stage,
    n.contact_name,
    n.note_text
from {{ ref('stg_synthetic__call_notes') }} n
left join {{ ref('fct_opportunities') }} o on n.opportunity_id = o.opportunity_id
