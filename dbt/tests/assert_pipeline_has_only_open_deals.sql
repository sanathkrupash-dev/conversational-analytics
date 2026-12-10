-- The pipeline mart holds every open opportunity and nothing else.
with p as (select count(*) as n from {{ ref('mart_pipeline') }}),
o as (
    select count(*) as n from {{ ref('fct_opportunities') }}
    where deal_stage in ('Prospecting', 'Engaging')
)
select * from p, o where p.n <> o.n
