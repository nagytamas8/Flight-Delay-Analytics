{# Typed hourly weather, timestamps in UTC. #}
select
    airport_iata                                   as airport_code,
    time_utc::timestamp                            as weather_hour_utc,
    temperature_2m::double precision               as temperature_c,
    relative_humidity_2m::double precision         as humidity_pct,
    coalesce(precipitation::double precision, 0)   as precipitation_mm,
    coalesce(rain::double precision, 0)            as rain_mm,
    coalesce(snowfall::double precision, 0)        as snowfall_cm,
    cloud_cover::double precision                  as cloud_cover_pct,
    pressure_msl::double precision                 as pressure_hpa,
    wind_speed_10m::double precision               as wind_speed_kmh,
    wind_gusts_10m::double precision               as wind_gust_kmh,
    weather_code::numeric::int                     as weather_code,
    visibility::double precision                   as visibility_m
from {{ source('raw', 'weather_hourly') }}
where time_utc is not null
