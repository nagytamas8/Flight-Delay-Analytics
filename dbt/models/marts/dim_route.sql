{{ config(indexes=[{'columns': ['route_key'], 'unique': true}]) }}

{# Route dimension: directed airport pair with popularity and great-circle geometry. #}
with agg as (
    select
        origin_airport, dest_airport,
        count(*)                       as flights_count,
        count(distinct airline_code)   as airlines_observed,
        avg(distance_miles)            as distance_miles
    from {{ ref('stg_flights') }}
    group by 1, 2
),
of_routes as (
    select source_airport, dest_airport, count(distinct airline_code) as openflights_airlines
    from {{ ref('stg_routes') }}
    group by 1, 2
)
select
    a.origin_airport || '-' || a.dest_airport      as route_key,
    a.origin_airport                               as origin_airport_key,
    a.dest_airport                                 as dest_airport_key,
    a.flights_count,
    a.airlines_observed,
    round(a.distance_miles, 1)                     as distance_miles,
    -- route popularity: percentile of flight count (1.0 = busiest) and quartile band
    round((percent_rank() over (order by a.flights_count))::numeric, 4)::double precision as popularity_pct,
    ntile(4) over (order by a.flights_count)       as popularity_quartile,
    coalesce(r.openflights_airlines, 0)            as openflights_airlines,
    (r.source_airport is not null)                 as in_openflights_network,
    o.latitude                                     as origin_lat,
    o.longitude                                    as origin_lon,
    d.latitude                                     as dest_lat,
    d.longitude                                    as dest_lon
from agg a
join {{ ref('dim_airport') }} o on o.airport_key = a.origin_airport
join {{ ref('dim_airport') }} d on d.airport_key = a.dest_airport
left join of_routes r on r.source_airport = a.origin_airport and r.dest_airport = a.dest_airport
