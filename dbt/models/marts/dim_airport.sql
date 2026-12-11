{{ config(indexes=[{'columns': ['airport_key'], 'unique': true}]) }}

{# Airport dimension incl. route-network degree (from the OpenFlights route table). #}
with used as (
    select distinct origin_airport as iata from {{ ref('stg_flights') }}
    union
    select distinct dest_airport from {{ ref('stg_flights') }}
),
pairs as (
    select distinct source_airport as a, dest_airport as b from {{ ref('stg_routes') }}
),
out_deg as (select a as iata, count(*) as out_degree from pairs group by a),
in_deg  as (select b as iata, count(*) as in_degree  from pairs group by b),
nbr as (
    select iata, count(distinct neighbour) as degree
    from (
        select a as iata, b as neighbour from pairs
        union all
        select b, a from pairs
    ) x
    group by iata
),
routes_cnt as (
    select source_airport as iata, count(*) as openflights_route_count
    from {{ ref('stg_routes') }} group by 1
)
select
    a.iata_code                         as airport_key,
    a.iata_code,
    a.icao_code,
    a.airport_name,
    coalesce(b.city, a.city)            as city,
    b.state,
    a.country,
    a.latitude,
    a.longitude,
    a.altitude_ft,
    a.tz_database,
    a.tz_offset_hours,
    coalesce(o.out_degree, 0)           as out_degree,
    coalesce(i.in_degree, 0)            as in_degree,
    coalesce(n.degree, 0)               as degree,
    coalesce(r.openflights_route_count, 0) as openflights_route_count
from {{ ref('stg_airports') }} a
join used u on u.iata = a.iata_code
left join {{ ref('stg_bts_airports') }} b on b.iata_code = a.iata_code
left join out_deg o on o.iata = a.iata_code
left join in_deg  i on i.iata = a.iata_code
left join nbr     n on n.iata = a.iata_code
left join routes_cnt r on r.iata = a.iata_code
