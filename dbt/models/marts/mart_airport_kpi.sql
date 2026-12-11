{{ config(indexes=[{'columns': ['airport_key'], 'unique': true}]) }}

{# Origin-airport KPIs. delay_risk_index (0-100) = weighted percentile ranks of delay rate, cancellation
   rate and P90 delay, computed only over airports with enough traffic. #}
with agg as (
    select
        f.origin_airport_key                                               as airport_key,
        count(*)                                                           as flights,
        avg(f.is_cancelled::numeric)                                       as cancelled_rate,
        avg(f.departure_delay_min)                                         as avg_dep_delay_min,
        percentile_cont(0.9) within group (order by f.departure_delay_min) as p90_dep_delay_min,
        avg((f.departure_delay_min > {{ var('delay_threshold_min') }})::int) filter (where f.is_cancelled = 0) as delayed_share,
        avg(f.arrival_delay_min)                                           as avg_arr_delay_min,
        sum(f.weather_delay_min)                                           as weather_delay_min_total,
        sum(f.late_aircraft_delay_min)                                     as late_aircraft_delay_min_total,
        sum(coalesce(f.weather_delay_min,0) + coalesce(f.air_system_delay_min,0) + coalesce(f.security_delay_min,0)
            + coalesce(f.airline_delay_min,0) + coalesce(f.late_aircraft_delay_min,0)) as attributed_delay_min_total,
        avg(w.weather_severity)                                            as avg_weather_severity,
        avg(w.is_adverse_weather::int)                                     as adverse_weather_share
    from {{ ref('fact_flight') }} f
    left join {{ ref('dim_weather_hour') }} w on w.weather_key = f.origin_weather_key
    where f.is_diverted = 0
    group by 1
),
scored as (
    select
        a.*,
        percent_rank() over (order by delayed_share)     as r_delay,
        percent_rank() over (order by cancelled_rate)    as r_cancel,
        percent_rank() over (order by p90_dep_delay_min) as r_p90
    from agg a
    where flights >= {{ var('min_flights_airport') }}
)
select
    s.airport_key,
    d.airport_name, d.city, d.state, d.latitude, d.longitude,
    d.degree, d.in_degree, d.out_degree,
    s.flights,
    round(s.cancelled_rate::numeric, 4)::double precision               as cancelled_rate,
    round(s.avg_dep_delay_min::numeric, 2)::double precision            as avg_dep_delay_min,
    round(s.p90_dep_delay_min::numeric, 1)::double precision            as p90_dep_delay_min,
    round(s.delayed_share::numeric, 4)::double precision                as delayed_share,
    round(s.avg_arr_delay_min::numeric, 2)::double precision            as avg_arr_delay_min,
    round((s.weather_delay_min_total / nullif(s.attributed_delay_min_total, 0))::numeric, 4)::double precision       as weather_delay_share,
    round((s.late_aircraft_delay_min_total / nullif(s.attributed_delay_min_total, 0))::numeric, 4)::double precision  as late_aircraft_delay_share,
    round(s.avg_weather_severity::numeric, 3)::double precision         as avg_weather_severity,
    round(s.adverse_weather_share::numeric, 4)::double precision        as adverse_weather_share,
    round((100 * (0.5 * s.r_delay + 0.3 * s.r_cancel + 0.2 * s.r_p90))::numeric, 1)::double precision as delay_risk_index,
    case ntile(3) over (order by s.delayed_share)
        when 1 then '1 low'
        when 2 then '2 medium'
        else '3 high'
    end                                                                 as delay_band
from scored s
join {{ ref('dim_airport') }} d on d.airport_key = s.airport_key
