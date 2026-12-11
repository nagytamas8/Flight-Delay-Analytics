-- The fact table must never contain more rows than the staged flights (joins must not fan out).
select 1
from (select count(*) as n from {{ ref('fact_flight') }}) f,
     (select count(*) as n from {{ ref('stg_flights') }}) s
where f.n > s.n
