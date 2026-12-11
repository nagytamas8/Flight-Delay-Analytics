{{ config(indexes=[{'columns': ['route_key'], 'unique': true}]) }}

select
    r.route_key,
    r.origin_airport_key,
    r.dest_airport_key,
    r.origin_lat, r.origin_lon, r.dest_lat, r.dest_lon,
    r.distance_miles,
    r.popularity_pct,
    r.in_openflights_network,
    count(*)                                                                  as flights,
    round(avg(f.is_cancelled::numeric), 4)::double precision                  as cancelled_rate,
    round(avg(f.departure_delay_min)::numeric, 2)::double precision           as avg_dep_delay_min,
    round(percentile_cont(0.9) within group (order by f.departure_delay_min)::numeric, 1)::double precision as p90_dep_delay_min,
    round(avg((f.departure_delay_min > {{ var('delay_threshold_min') }})::int)
          filter (where f.is_cancelled = 0)::numeric, 4)::double precision    as delayed_share,
    round(avg(w.weather_severity)::numeric, 3)::double precision              as avg_weather_severity,
    (count(*) >= {{ var('min_flights_route') }})                              as is_reliable_sample,
    case ntile(3) over (order by avg((f.departure_delay_min > {{ var('delay_threshold_min') }})::int)
                                 filter (where f.is_cancelled = 0))
        when 1 then '1 low' when 2 then '2 medium' else '3 high'
    end                                                                       as delay_band
from {{ ref('fact_flight') }} f
join {{ ref('dim_route') }} r on r.route_key = f.route_key
left join {{ ref('dim_weather_hour') }} w on w.weather_key = f.origin_weather_key
where f.is_diverted = 0
group by r.route_key, r.origin_airport_key, r.dest_airport_key, r.origin_lat, r.origin_lon,
         r.dest_lat, r.dest_lon, r.distance_miles, r.popularity_pct, r.in_openflights_network
