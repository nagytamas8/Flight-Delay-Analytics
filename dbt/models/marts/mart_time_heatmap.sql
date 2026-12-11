select
    dd.month,
    dd.day_of_week,
    f.dep_hour_local                                                      as dep_hour,
    count(*)                                                              as flights,
    sum((f.departure_delay_min > {{ var('delay_threshold_min') }})::int)  as delayed_flights,
    sum(f.departure_delay_min)                                            as dep_delay_min_sum
from {{ ref('fact_flight') }} f
join {{ ref('dim_date') }} dd on dd.date_key = f.date_key
where f.is_cancelled = 0 and f.is_diverted = 0 and f.departure_delay_min is not null
group by 1, 2, 3
