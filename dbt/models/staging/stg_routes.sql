{# OpenFlights route network: one row per (airline, origin, destination). #}
select
    airline                         as airline_code,
    source_airport                  as source_airport,
    dest_airport                    as dest_airport,
    coalesce(nullif(stops, '')::int, 0) as stops
from {{ source('raw', 'openflights_routes') }}
where source_airport ~ '^[A-Z]{3}$'
  and dest_airport   ~ '^[A-Z]{3}$'
  and source_airport <> dest_airport
