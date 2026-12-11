{{ config(tags=['post_analytics'], indexes=[{'columns': ['airport_key'], 'unique': true}]) }}

{# Airport KPIs + graph centrality (Python/NetworkX) + model score (Python/sklearn).
   overall_risk_score blends observed risk (60 %) and the airport's role as a delay-spreading node (40 %). #}
select
    k.*,
    n.of_betweenness, n.of_pagerank, n.obs_betweenness, n.obs_pagerank, n.obs_weighted_degree,
    n.k_core, n.delay_spread_score,
    m.mean_pred_prob   as model_mean_delay_prob,
    round((0.6 * k.delay_risk_index + 0.4 * 100 * coalesce(n.delay_spread_score, 0))::numeric, 1)::double precision as overall_risk_score,
    rank() over (order by 0.6 * k.delay_risk_index + 0.4 * 100 * coalesce(n.delay_spread_score, 0) desc) as risk_rank
from {{ ref('mart_airport_kpi') }} k
left join {{ source('analytics', 'airport_network_metrics') }} n on n.airport_key = k.airport_key
left join {{ source('analytics', 'airport_model_scores') }}    m on m.airport_key = k.airport_key
