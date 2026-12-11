{{ config(tags=['post_analytics'], indexes=[{'columns': ['route_key'], 'unique': true}]) }}

{# Routes with enough traffic, ranked by a blend of observed delay rate and model-predicted risk. #}
select
    k.*,
    s.mean_pred_prob   as model_mean_delay_prob,
    round((100 * (0.5 * k.delayed_share + 0.5 * coalesce(s.mean_pred_prob, k.delayed_share)))::numeric, 1)::double precision as route_risk_score,
    rank() over (order by 0.5 * k.delayed_share + 0.5 * coalesce(s.mean_pred_prob, k.delayed_share) desc) as risk_rank
from {{ ref('mart_route_kpi') }} k
left join {{ source('analytics', 'route_risk_scores') }} s on s.route_key = k.route_key
where k.is_reliable_sample
