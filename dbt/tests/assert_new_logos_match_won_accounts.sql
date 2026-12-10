-- Every account that has ever been won is exactly one new logo.
with logos as (select count(*) as n from {{ ref('mart_new_logos') }}),
won_accounts as (
    select count(distinct account_name) as n
    from {{ ref('fct_opportunities') }}
    where is_won and account_name is not null
)
select * from logos, won_accounts where logos.n <> won_accounts.n
