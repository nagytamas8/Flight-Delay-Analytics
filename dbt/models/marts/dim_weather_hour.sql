{{ config(indexes=[
    {'columns': ['weather_key'], 'unique': true},
    {'columns': ['airport_key', 'weather_hour_utc'], 'unique': true}
]) }}

{# Hourly weather per airport with categorical bands used by the dashboards.
   Open-Meteo's archive endpoint has no visibility; fog (WMO 45/48) is used as a proxy when it is NULL. #}
with w as (
    select distinct on (airport_code, weather_hour_utc) *
    from {{ ref('stg_weather_hourly') }}
    order by airport_code, weather_hour_utc
),
banded as (
    select
        w.*,
        case
            when wind_gust_kmh is null then 'unknown'
            when wind_gust_kmh < 20 then '1 calm (<20)'
            when wind_gust_kmh < 40 then '2 breezy (20-40)'
            when wind_gust_kmh < 60 then '3 strong (40-60)'
            else '4 severe (60+)'
        end as wind_band,
        case
            when precipitation_mm = 0 then '1 none'
            when precipitation_mm < 2.5 then '2 light (<2.5mm)'
            when precipitation_mm < 7.6 then '3 moderate (2.5-7.6mm)'
            else '4 heavy (7.6mm+)'
        end as precip_band,
        case
            when temperature_c is null then 'unknown'
            when temperature_c < 0 then '1 freezing (<0C)'
            when temperature_c < 10 then '2 cold (0-10C)'
            when temperature_c < 25 then '3 mild (10-25C)'
            else '4 hot (25C+)'
        end as temp_band,
        case
            when visibility_m is not null then
                case when visibility_m < 1600 then '1 poor (<1.6km)'
                     when visibility_m < 5000 then '2 reduced (1.6-5km)'
                     else '3 good (5km+)' end
            when weather_code in (45, 48) then '1 poor (<1.6km)'
            else '3 good (5km+)'
        end as visibility_band
    from w
)
select
    airport_code || '_' || to_char(weather_hour_utc, 'YYYYMMDDHH24') as weather_key,
    airport_code                                                     as airport_key,
    weather_hour_utc,
    temperature_c, humidity_pct, precipitation_mm, rain_mm, snowfall_cm, cloud_cover_pct,
    pressure_hpa, wind_speed_kmh, wind_gust_kmh, visibility_m, weather_code,
    wind_band, precip_band, temp_band, visibility_band,
    -- simple composite severity (0 = benign); each term contributes ~1 for clearly bad conditions
    round((
        greatest(coalesce(wind_gust_kmh, 0) - 30, 0) / 25.0
        + least(precipitation_mm, 8) / 4.0
        + case when snowfall_cm > 0.1 then 1 else 0 end
        + case when weather_code in (45, 48) then 1 else 0 end
        + case when weather_code >= 95 then 1.5 else 0 end
    )::numeric, 3)::double precision                                 as weather_severity,
    (
        coalesce(wind_gust_kmh, 0) >= 50
        or precipitation_mm >= 2.5
        or snowfall_cm > 0.2
        or weather_code in (45, 48)
        or weather_code >= 95
    )                                                                as is_adverse_weather
from banded
