select
    a.airline_key,
    a.airline_name,
    dd.month_start,
    count(*)                                                                as flights,
    sum((f.departure_delay_min > {{ var('delay_threshold_min') }})::int)    as delayed_flights,
    sum(f.is_cancelled)                                                     as cancelled_flights,
    round(avg(f.departure_delay_min)::numeric, 2)::double precision         as avg_dep_delay_min,
    round(avg(f.arrival_delay_min)::numeric, 2)::double precision           as avg_arr_delay_min,
    round((sum((f.departure_delay_min > {{ var('delay_threshold_min') }})::int)::numeric
           / nullif(count(*) filter (where f.is_cancelled = 0), 0))::numeric, 4)::double precision as delayed_share
from {{ ref('fact_flight') }} f
join {{ ref('dim_airline') }} a on a.airline_key = f.airline_key
join {{ ref('dim_date') }} dd on dd.date_key = f.date_key
group by 1, 2, 3
