-- =============================================================================
-- int_site_visitors
-- Source : nomad-503212.staging.stg_ab_exposures
--          nomad-503212.intermediate.int_site_signups
--          nomad-503212.intermediate.int_site_experiments
-- Grain  : 1 row = 1 enrolled visitor in 1 experiment (visitor_id, experiment_id)
-- PII    : none. visitor_id is a random ID.
--
-- Analysis input for the primary metric, the waitlist signup rate. The
-- population is: WHERE is_primary AND is_in_window.
--
-- Logic (08_ab_test_plan.md sections 4 and 5)
--   1. Every enrolled visitor stays in the view; the exclusions are flags.
--   2. is_primary = none of the pre-registered exclusions applies: internal,
--      survey, portfolio, returning from the soft launch. It does not include
--      the window.
--   3. is_returning_from_soft_launch: in the A/B test, first seen before its
--      start. Always FALSE in the soft launch.
--   4. signed_up = at least one signup of the same visitor in the same
--      experiment, inside its window, not internal and not a duplicate email.
--   5. source_group follows query 4a of soft_launch_monitoring.sql.
--
-- signed_up is an outcome. Do not aggregate it by variant before the analysis.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.intermediate.int_site_visitors` AS
WITH signups AS (
  SELECT
    visitor_id,
    experiment_id,
    MIN(created_at) AS first_signup_at
  FROM `nomad-503212.intermediate.int_site_signups`
  WHERE is_in_window
    AND visitor_id IS NOT NULL
    AND experiment_id IS NOT NULL
    AND NOT is_internal
    AND NOT COALESCE(is_duplicate_email, FALSE)
  GROUP BY visitor_id, experiment_id
),
visitors AS (
  SELECT
    e.visitor_id,
    e.experiment_id,
    x.phase,
    e.variant,
    e.first_seen_at,
    e.exposed_at,
    DATE(e.exposed_at, 'Europe/Madrid')                  AS exposed_date,
    e.lang,
    e.device_type,
    e.landing_path,
    LOWER(e.utm_source)                                  AS utm_source,
    LOWER(e.utm_medium)                                  AS utm_medium,
    LOWER(e.utm_campaign)                                AS utm_campaign,
    LOWER(e.referrer_domain)                             AS referrer_domain,
    COALESCE(e.is_internal, FALSE)                       AS is_internal,
    COALESCE(LOWER(e.utm_source) = 'survey', FALSE)      AS is_survey,
    COALESCE(LOWER(e.utm_campaign) = 'portfolio', FALSE) AS is_portfolio,
    COALESCE(e.exposed_at >= x.start_at AND e.exposed_at < x.end_at, FALSE) AS is_in_window,
    COALESCE(x.phase = 'ab_test' AND e.first_seen_at < x.start_at, FALSE)   AS is_returning_from_soft_launch
  FROM `nomad-503212.staging.stg_ab_exposures` AS e
  LEFT JOIN `nomad-503212.intermediate.int_site_experiments` AS x
    ON x.experiment_id = e.experiment_id
)
SELECT
  v.*,
  CASE
    WHEN v.is_survey                   THEN 'survey'
    WHEN v.is_portfolio                THEN 'portfolio'
    WHEN v.utm_source IS NOT NULL      THEN CONCAT(v.utm_source, ' / ', COALESCE(v.utm_medium, '-'))
    WHEN v.referrer_domain IS NOT NULL THEN CONCAT('ref: ', v.referrer_domain)
    ELSE 'direct'
  END                                                    AS source_group,
  NOT (v.is_internal OR v.is_survey OR v.is_portfolio OR v.is_returning_from_soft_launch) AS is_primary,
  s.visitor_id IS NOT NULL                               AS signed_up,
  s.first_signup_at
FROM visitors AS v
LEFT JOIN signups AS s
  ON  s.visitor_id    = v.visitor_id
  AND s.experiment_id = v.experiment_id;
