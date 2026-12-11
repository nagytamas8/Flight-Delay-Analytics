-- Time-zone normalisation sanity check: UTC minus local must stay within real-world offsets (-12h..+14h)
select flight_id
from {{ ref('fact_flight') }}
where (sched_dep_utc - sched_dep_local) not between interval '-14 hours' and interval '14 hours'
