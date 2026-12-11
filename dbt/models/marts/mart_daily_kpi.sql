select
    dd.full_date,
    dd.month_start,
    count(*)                                                             as flights,
    sum((f.departure_delay_min > {{ var('delay_threshold_min') }})::int) as delayed_flights,
    sum(f.is_cancelled)                                                  as cancelled_flights,
    round(avg(f.departure_delay_min)::numeric, 2)::double precision      as avg_dep_delay_min,
    round(avg(w.is_adverse_weather::int)::numeric, 4)::double precision  as adverse_weather_share,
    round(avg(w.weather_severity)::numeric, 3)::double precision         as avg_weather_severity
from {{ ref('fact_flight') }} f
join {{ ref('dim_date') }} dd on dd.date_key = f.date_key
left join {{ ref('dim_weather_hour') }} w on w.weather_key = f.origin_weather_key
group by 1, 2
