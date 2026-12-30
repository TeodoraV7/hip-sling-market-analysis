-- =============================================================================
-- int_site_consent
-- Source : nomad-503212.staging.stg_cookie_consent
--          nomad-503212.intermediate.int_site_experiments
-- Grain  : 1 row = 1 decision in the cookie banner (consent_id)
-- PII    : none. A decision is not linked to a visitor.
--
-- Cookie consent decisions. A visitor who changes their mind has two rows, so
-- rates are per decision, not per visitor. The log has no experiment: a decision
-- gets the experiment whose window it falls in.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.intermediate.int_site_consent` AS
WITH windows AS (
  -- An array, because BigQuery has no LEFT JOIN on a date range alone
  SELECT ARRAY_AGG(STRUCT(experiment_id, start_at, end_at)) AS windows
  FROM `nomad-503212.intermediate.int_site_experiments`
),
decisions AS (
  SELECT
    c.*,
    (SELECT MAX(w.experiment_id)
     FROM UNNEST(x.windows) AS w
     WHERE c.created_at >= w.start_at
       AND c.created_at <  w.end_at) AS window_experiment_id
  FROM `nomad-503212.staging.stg_cookie_consent` AS c
  CROSS JOIN windows AS x
)
SELECT
  c.id                                                   AS consent_id,
  c.created_at,
  DATE(c.created_at, 'Europe/Madrid')                    AS created_date,
  c.decision,
  c.lang,
  c.landing_path,
  COALESCE(c.is_internal, FALSE)                         AS is_internal,
  c.window_experiment_id,
  c.window_experiment_id IS NOT NULL                     AS is_in_window
FROM decisions AS c;
