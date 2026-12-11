{{ config(indexes=[{'columns': ['airline_key'], 'unique': true}]) }}

select
    airline_code as airline_key,
    airline_code,
    airline_name,
    airline_country,
    callsign
from {{ ref('stg_airlines') }}
