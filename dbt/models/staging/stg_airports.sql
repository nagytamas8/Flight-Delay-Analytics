{# OpenFlights airports, de-duplicated by IATA, with only time zones Postgres understands. #}
with src as (
    select * from {{ source('raw', 'openflights_airports') }}
    where iata ~ '^[A-Z]{3}$'
      and latitude is not null and longitude is not null
),
valid_tz as (
    select s.*
    from src s
    join pg_timezone_names z on z.name = s.tz_database
),
ranked as (
    select *, row_number() over (partition by iata order by airport_id::int) as rn
    from valid_tz
)
select
    iata                           as iata_code,
    icao                           as icao_code,
    name                           as airport_name,
    city,
    country,
    latitude::double precision     as latitude,
    longitude::double precision    as longitude,
    nullif(altitude, '')::numeric::int as altitude_ft,
    nullif(tz_offset, '')::numeric as tz_offset_hours,
    tz_database
from ranked
where rn = 1
