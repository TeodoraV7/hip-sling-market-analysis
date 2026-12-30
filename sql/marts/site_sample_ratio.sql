-- =============================================================================
-- site_sample_ratio
-- Source : nomad-503212.intermediate.int_site_visitors
--          nomad-503212.intermediate.int_site_experiments
-- Grain  : 1 row = 1 day of an experiment window (date, experiment_id)
-- PII    : none. Aggregated.
--
-- Sample ratio of the primary population, cumulative up to and including each
-- day. It shows how many visitors each variant has, never an outcome.
--
-- Logic
--   1. One row for each day from the start of the window to today or its last
--      day, also for days without visitors.
--   2. chi_square tests the 50/50 split (1 degree of freedom). is_srm_flagged
--      when it is above 6.635, i.e. p < 0.01 (08_ab_test_plan.md section 4).
--      Diagnostic only, not part of the verdict.
--   3. Looking every day raises the chance of one false flag along the way. Act
--      on a flag that stays, not on a single day.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.marts.site_sample_ratio` AS
WITH days AS (
  SELECT
    x.experiment_id,
    x.control_variant,
    x.test_variant,
    day AS date
  FROM `nomad-503212.intermediate.int_site_experiments` AS x
  CROSS JOIN UNNEST(GENERATE_DATE_ARRAY(
    DATE(x.start_at, 'Europe/Madrid'),
    LEAST(
      DATE(CURRENT_TIMESTAMP(), 'Europe/Madrid'),
      DATE(TIMESTAMP_SUB(x.end_at, INTERVAL 1 SECOND), 'Europe/Madrid')))) AS day
  WHERE x.start_at IS NOT NULL AND x.end_at IS NOT NULL
),
cumulative AS (
  SELECT
    d.date,
    d.experiment_id,
    COUNTIF(v.variant = d.control_variant) AS visitors_control,
    COUNTIF(v.variant = d.test_variant)    AS visitors_test
  FROM days AS d
  LEFT JOIN `nomad-503212.intermediate.int_site_visitors` AS v
    ON  v.experiment_id = d.experiment_id
    AND v.exposed_date <= d.date
    AND v.is_primary
    AND v.is_in_window
  GROUP BY d.date, d.experiment_id
),
tested AS (
  SELECT
    *,
    visitors_control + visitors_test AS visitors,
    SAFE_DIVIDE(
      POW(visitors_control - visitors_test, 2),
      visitors_control + visitors_test) AS chi_square
  FROM cumulative
)
SELECT
  date,
  experiment_id,
  visitors_control,
  visitors_test,
  visitors,
  SAFE_DIVIDE(visitors_control, visitors) AS share_control,
  chi_square,
  COALESCE(chi_square > 6.635, FALSE)     AS is_srm_flagged
FROM tested;
