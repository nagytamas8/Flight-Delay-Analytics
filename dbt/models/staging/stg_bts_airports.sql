select
    iata_code,
    airport  as airport_name,
    city,
    state,
    country
from {{ source('raw', 'bts_airports') }}
