-- =============================================================================
-- site_daily_traffic
-- Source : nomad-503212.intermediate.int_site_visitors
--          nomad-503212.intermediate.int_site_signups
--          nomad-503212.intermediate.int_site_experiments
-- Grain  : 1 row = 1 day, experiment and source group (date, experiment_id, source_group)
-- PII    : none. Aggregated.
--
-- Daily traffic for the monitoring page of the Looker dashboard. External traffic
-- inside the experiment window only; days in Europe/Madrid.
--
-- Logic
--   1. enrolled_visitors counts every external visitor, primary_visitors those
--      left after the exclusions of the plan. The exit criterion of the soft
--      launch (300) is the sum of primary_visitors.
--   2. signups counts all external signups, also those without analytics consent.
--      It is therefore not the numerator of the signup rate.
--   3. signups is NULL until outcomes_visible_from, and until then no row exists
--      only because of a signup. It is never split by variant.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.marts.site_daily_traffic` AS
WITH visitors AS (
  SELECT
    exposed_date        AS date,
    experiment_id,
    source_group,
    COUNT(*)            AS enrolled_visitors,
    COUNTIF(is_primary) AS primary_visitors
  FROM `nomad-503212.intermediate.int_site_visitors`
  WHERE is_in_window AND NOT is_internal
  GROUP BY exposed_date, experiment_id, source_group
),
visible_experiments AS (
  SELECT experiment_id
  FROM `nomad-503212.intermediate.int_site_experiments`
  WHERE outcomes_visible_from <= CURRENT_TIMESTAMP()
),
signups AS (
  SELECT
    s.created_date         AS date,
    s.window_experiment_id AS experiment_id,
    s.source_group,
    COUNT(*)               AS signups
  FROM `nomad-503212.intermediate.int_site_signups` AS s
  JOIN visible_experiments AS x
    ON x.experiment_id = s.window_experiment_id
  WHERE NOT s.is_internal
    AND NOT COALESCE(s.is_duplicate_email, FALSE)
  GROUP BY s.created_date, s.window_experiment_id, s.source_group
),
joined AS (
  SELECT
    COALESCE(v.date, s.date)                   AS date,
    COALESCE(v.experiment_id, s.experiment_id) AS experiment_id,
    COALESCE(v.source_group, s.source_group)   AS source_group,
    COALESCE(v.enrolled_visitors, 0)           AS enrolled_visitors,
    COALESCE(v.primary_visitors, 0)            AS primary_visitors,
    COALESCE(s.signups, 0)                     AS signups
  FROM visitors AS v
  FULL OUTER JOIN signups AS s
    ON  s.date          = v.date
    AND s.experiment_id = v.experiment_id
    AND s.source_group  = v.source_group
)
SELECT
  j.date,
  j.experiment_id,
  j.source_group,
  j.enrolled_visitors,
  j.primary_visitors,
  IF(x.experiment_id IS NOT NULL, j.signups, NULL) AS signups
FROM joined AS j
LEFT JOIN visible_experiments AS x
  ON x.experiment_id = j.experiment_id;
