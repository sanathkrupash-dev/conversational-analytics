-- Each account can only be a "new logo" once.
select account_name, count(*) as n
from {{ ref('fct_opportunities') }}
where is_new_logo_win
group by 1
having count(*) > 1
