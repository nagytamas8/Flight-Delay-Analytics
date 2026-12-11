{# BTS airline lookup enriched with the active OpenFlights airline of the same IATA code. #}
with of as (
    select iata, country, callsign,
           row_number() over (partition by iata order by (active = 'Y') desc, airline_id::int) as rn
    from {{ source('raw', 'openflights_airlines') }}
    where iata ~ '^[A-Z0-9]{2}$'
)
select
    b.iata_code                    as airline_code,
    b.airline                      as airline_name,
    of.country                     as airline_country,
    of.callsign
from {{ source('raw', 'bts_airlines') }} b
left join of on of.iata = b.iata_code and of.rn = 1
