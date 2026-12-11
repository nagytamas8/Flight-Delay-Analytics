{# Additive counts so Superset can aggregate any pair of band dimensions correctly:
   delay rate = SUM(delayed_flights) / SUM(flights). #}
select
    w.wind_band,
    w.precip_band,
    w.temp_band,
    w.visibility_band,
    count(*)                                                              as flights,
    sum((f.departure_delay_min > {{ var('delay_threshold_min') }})::int)  as delayed_flights,
    sum(f.departure_delay_min)                                            as dep_delay_min_sum
from {{ ref('fact_flight') }} f
join {{ ref('dim_weather_hour') }} w on w.weather_key = f.origin_weather_key
where f.is_cancelled = 0 and f.is_diverted = 0 and f.departure_delay_min is not null
group by 1, 2, 3, 4
