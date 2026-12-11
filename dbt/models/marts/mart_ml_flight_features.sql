{{ config(indexes=[{'columns': ['flight_id'], 'unique': true}]) }}

{# Flat, model-ready feature table (non-cancelled flights). The Python step adds graph centralities. #}
select
    f.flight_id,
    dd.full_date                          as flight_date,
    f.is_delayed_15::int                  as is_delayed_15,
    f.departure_delay_min,
    f.origin_airport_key                  as origin_airport,
    f.dest_airport_key                    as dest_airport,
    f.route_key,
    f.airline_key                         as airline,
    -- calendar / operations
    dd.month, dd.day_of_week, f.dep_hour_local as dep_hour, dd.is_weekend::int as is_weekend,
    -- weather at origin, scheduled departure hour
    w.temperature_c, w.humidity_pct, w.precipitation_mm, w.snowfall_cm, w.cloud_cover_pct,
    w.pressure_hpa, w.wind_speed_kmh, w.wind_gust_kmh, w.visibility_m,
    w.weather_severity, w.is_adverse_weather::int as is_adverse_weather,
    (w.weather_key is not null)::int      as has_weather,
    -- network position / route
    o.degree                              as origin_degree,
    o.out_degree                          as origin_out_degree,
    d.degree                              as dest_degree,
    r.flights_count                       as route_flights_count,
    r.popularity_pct                      as route_popularity_pct,
    r.distance_miles                      as distance_miles
from {{ ref('fact_flight') }} f
join {{ ref('dim_date') }} dd            on dd.date_key = f.date_key
join {{ ref('dim_airport') }} o          on o.airport_key = f.origin_airport_key
join {{ ref('dim_airport') }} d          on d.airport_key = f.dest_airport_key
join {{ ref('dim_route') }} r            on r.route_key = f.route_key
left join {{ ref('dim_weather_hour') }} w on w.weather_key = f.origin_weather_key
where f.is_cancelled = 0
  and f.is_diverted = 0
  and f.departure_delay_min is not null
