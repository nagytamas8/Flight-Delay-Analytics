{{ config(indexes=[{'columns': ['date_key'], 'unique': true}]) }}

with bounds as (
    select min(flight_date) as d0, max(flight_date) as d1 from {{ ref('stg_flights') }}
),
days as (
    select d::date as full_date
    from bounds, generate_series(bounds.d0, bounds.d1, interval '1 day') as d
)
select
    to_char(full_date, 'YYYYMMDD')::int          as date_key,
    full_date,
    extract(year from full_date)::int            as year,
    extract(quarter from full_date)::int         as quarter,
    extract(month from full_date)::int           as month,
    to_char(full_date, 'Mon')                    as month_name,
    date_trunc('month', full_date)::date         as month_start,
    extract(isodow from full_date)::int          as day_of_week,   -- 1 = Monday
    to_char(full_date, 'Dy')                     as day_name,
    extract(isodow from full_date) >= 6          as is_weekend
from days
