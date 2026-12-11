{# Typed, filtered BTS flights. Times in the BTS file are local (hhmm) at the airport. #}
with typed as (
    select
        row_id                                         as flight_id,
        make_date(year::int, month::int, day::int)     as flight_date,
        airline                                        as airline_code,
        flight_number::int                             as flight_number,
        tail_number,
        origin_airport,
        destination_airport                            as dest_airport,
        scheduled_departure::numeric::int              as sched_dep_hhmm,
        departure_delay::numeric                       as departure_delay_min,
        arrival_delay::numeric                         as arrival_delay_min,
        taxi_out::numeric                              as taxi_out_min,
        scheduled_time::numeric                        as scheduled_time_min,
        distance::numeric                              as distance_miles,
        coalesce(cancelled::numeric::int, 0)           as is_cancelled,
        coalesce(diverted::numeric::int, 0)            as is_diverted,
        cancellation_reason,
        air_system_delay::numeric                      as air_system_delay_min,
        security_delay::numeric                        as security_delay_min,
        airline_delay::numeric                         as airline_delay_min,
        late_aircraft_delay::numeric                   as late_aircraft_delay_min,
        weather_delay::numeric                         as weather_delay_min
    from {{ source('raw', 'bts_flights') }}
    where year ~ '^[0-9]+$'
      -- Oct-Dec 2015 rows use numeric FAA ids instead of IATA codes; they cannot be joined
      and origin_airport ~ '^[A-Z]{3}$'
      and destination_airport ~ '^[A-Z]{3}$'
)
select
    *,
    -- 2400 becomes next-day 00:00 automatically
    flight_date::timestamp
      + make_interval(mins => (sched_dep_hhmm / 100) * 60 + (sched_dep_hhmm % 100)) as sched_dep_local
from typed
