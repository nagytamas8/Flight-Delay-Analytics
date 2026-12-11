-- Fails if any rate/share column leaves [0, 1].
select airport_key
from {{ ref('mart_airport_kpi') }}
where delayed_share not between 0 and 1
   or cancelled_rate not between 0 and 1
   or adverse_weather_share not between 0 and 1
