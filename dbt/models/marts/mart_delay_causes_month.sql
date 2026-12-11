{# BTS-reported delay cause minutes (only flights with arrival delay >= 15 carry a cause). #}
select
    dd.month_start,
    cause,
    sum(minutes) as delay_minutes
from {{ ref('fact_flight') }} f
join {{ ref('dim_date') }} dd on dd.date_key = f.date_key
cross join lateral (values
    ('airline',       f.airline_delay_min),
    ('air_system',    f.air_system_delay_min),
    ('security',      f.security_delay_min),
    ('late_aircraft', f.late_aircraft_delay_min),
    ('weather',       f.weather_delay_min)
) as c(cause, minutes)
where minutes is not null
group by 1, 2
