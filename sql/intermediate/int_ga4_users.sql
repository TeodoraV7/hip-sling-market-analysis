-- =============================================================================
-- int_ga4_users
-- Source : nomad-503212.intermediate.int_ga4_events
--          nomad-503212.intermediate.int_site_experiments
-- Grain  : 1 row = 1 GA4 user in 1 variant of 1 experiment
--          (user_pseudo_id, experiment_id, variant)
-- PII    : none.
--
-- Analysis input for the secondary metrics (08_ab_test_plan.md section 4).
--
-- Logic
--   1. The variant comes from the user's own events. GA4 and Supabase IDs are not
--      joined.
--   2. The metrics use all events of the user inside the window, also those
--      without a variant: GA4's own events (session_start, user_engagement) do
--      not carry it, and the engaged sessions would be too few without them.
--   3. n_variants > 1 marks a user seen in more than one variant. Such a user has
--      a row in each, with the same metrics. Leave them out of the analysis.
--   4. is_primary applies the exclusions of section 5 as far as GA4 knows them:
--      first visit from the survey or a portfolio post, or, in the A/B test, a
--      first visit before its start.
--
-- The metrics are outcomes. Do not aggregate them by variant before the analysis.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.intermediate.int_ga4_users` AS
WITH events AS (
  SELECT
    e.*,
    x.experiment_id AS window_experiment_id,
    x.phase,
    x.start_at
  FROM `nomad-503212.intermediate.int_ga4_events` AS e
  JOIN `nomad-503212.intermediate.int_site_experiments` AS x
    ON  e.event_at >= x.start_at
    AND e.event_at <  x.end_at
  WHERE e.user_pseudo_id IS NOT NULL
),
users AS (
  SELECT
    user_pseudo_id,
    window_experiment_id,
    MIN(first_seen_at)                                     AS first_seen_at,
    MIN(event_at)                                          AS first_event_at,
    MIN(device_type)                                       AS device_type,
    LOGICAL_OR(COALESCE(first_utm_source = 'survey', FALSE))      AS is_survey,
    LOGICAL_OR(COALESCE(first_utm_campaign = 'portfolio', FALSE)) AS is_portfolio,
    LOGICAL_OR(COALESCE(phase = 'ab_test' AND first_seen_at < start_at, FALSE)) AS is_returning_from_soft_launch,
    LOGICAL_OR(event_name = 'cta_click')                   AS has_cta_click,
    LOGICAL_OR(event_name = 'section_view' AND COALESCE(section_id = 'waitlist', FALSE)) AS reached_waitlist_section,
    LOGICAL_OR(event_name = 'waitlist_form_start')         AS has_form_start,
    LOGICAL_OR(event_name = 'waitlist_submit')             AS has_waitlist_submit,
    COUNT(DISTINCT ga_session_id)                          AS sessions,
    COUNT(DISTINCT IF(is_session_engaged, ga_session_id, NULL)) AS engaged_sessions
  FROM events
  GROUP BY user_pseudo_id, window_experiment_id
),
user_variants AS (
  SELECT DISTINCT user_pseudo_id, experiment_id, variant
  FROM events
  WHERE experiment_id = window_experiment_id AND variant IS NOT NULL
)
SELECT
  v.user_pseudo_id,
  v.experiment_id,
  v.variant,
  COUNT(*) OVER (PARTITION BY v.user_pseudo_id, v.experiment_id) AS n_variants,
  u.first_seen_at,
  u.first_event_at,
  u.device_type,
  u.is_survey,
  u.is_portfolio,
  u.is_returning_from_soft_launch,
  NOT (u.is_survey OR u.is_portfolio OR u.is_returning_from_soft_launch) AS is_primary,
  u.has_cta_click,
  u.reached_waitlist_section,
  u.has_form_start,
  u.has_waitlist_submit,
  u.sessions,
  u.engaged_sessions
FROM user_variants AS v
JOIN users AS u
  ON  u.user_pseudo_id       = v.user_pseudo_id
  AND u.window_experiment_id = v.experiment_id;
