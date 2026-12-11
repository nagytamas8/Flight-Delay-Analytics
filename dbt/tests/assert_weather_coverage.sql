{{ config(severity='warn') }}
-- Warn when fewer than 90 % of flights from weather-covered airports got a weather row
-- (e.g. WEATHER_TOP_N smaller than the airport count lowers overall coverage on purpose).
with covered_airports as (
    select distinct airport_key from {{ ref('dim_weather_hour') }}
),
x as (
    select count(*) as n, count(origin_weather_key) as with_weather
    from {{ ref('fact_flight') }} f
    join covered_airports c on c.airport_key = f.origin_airport_key
)
select * from x where n > 0 and with_weather::numeric / n < 0.90
