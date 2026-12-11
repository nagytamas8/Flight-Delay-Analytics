{{ config(indexes=[
    {'columns': ['flight_id'], 'unique': true},
    {'columns': ['origin_airport_key']},
    {'columns': ['route_key']},
    {'columns': ['date_key']},
    {'columns': ['origin_weather_key']}
]) }}

{# Fact table, grain = one scheduled flight. Local scheduled departure is converted to UTC with the
   origin airport's IANA time zone, rounded to the nearest hour and joined to that hour's weather. #}
with base as (
    select
        f.*,
        o.tz_database,
        (f.sched_dep_local at time zone o.tz_database) at time zone 'UTC' as sched_dep_utc
    from {{ ref('stg_flights') }} f
    join {{ ref('dim_airport') }} o on o.airport_key = f.origin_airport
    join {{ ref('dim_airport') }} d on d.airport_key = f.dest_airport
    join {{ ref('dim_airline') }} a on a.airline_key = f.airline_code
)
select
    b.flight_id,
    to_char(b.flight_date, 'YYYYMMDD')::int                      as date_key,
    b.airline_code                                               as airline_key,
    b.origin_airport                                             as origin_airport_key,
    b.dest_airport                                               as dest_airport_key,
    b.origin_airport || '-' || b.dest_airport                    as route_key,
    w.weather_key                                                as origin_weather_key,
    b.flight_number,
    b.sched_dep_local,
    b.sched_dep_utc,
    extract(hour from b.sched_dep_local)::int                    as dep_hour_local,
    b.departure_delay_min,
    b.arrival_delay_min,
    b.distance_miles,
    b.is_cancelled,
    b.is_diverted,
    b.cancellation_reason,
    b.air_system_delay_min,
    b.security_delay_min,
    b.airline_delay_min,
    b.late_aircraft_delay_min,
    b.weather_delay_min,
    case
        when b.is_cancelled = 1 then null
        else (b.departure_delay_min > {{ var('delay_threshold_min') }})
    end                                                          as is_delayed_15,
    case
        when b.is_cancelled = 1 then 'cancelled'
        when b.is_diverted = 1 then 'diverted'
        when b.departure_delay_min is null then 'unknown'
        when b.departure_delay_min <= {{ var('delay_threshold_min') }} then 'on_time'
        when b.departure_delay_min <= 60 then 'minor (15-60)'
        when b.departure_delay_min <= 180 then 'major (60-180)'
        else 'severe (180+)'
    end                                                          as delay_category
from base b
left join {{ ref('dim_weather_hour') }} w
       on w.airport_key = b.origin_airport
      and w.weather_hour_utc = date_trunc('hour', b.sched_dep_utc + interval '30 minutes')
