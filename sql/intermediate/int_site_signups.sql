-- =============================================================================
-- int_site_signups
-- Source : nomad-503212.staging.stg_waitlist_signups
--          nomad-503212.intermediate.int_site_experiments
-- Grain  : 1 row = 1 waitlist signup (signup_id)
-- PII    : none. Email never leaves Supabase.
--
-- Waitlist signups with their attribution and experiment window.
--
-- Logic
--   1. A signup without analytics consent has no visitor and no experiment. It
--      gets the experiment whose window it falls in (window_experiment_id), so
--      that it counts in the total waitlist size. It never enters the signup
--      rate, which needs a visitor_id.
--   2. is_in_window: created inside the window of its own experiment, or of any
--      experiment when it has none.
--   3. source_group follows query 4b of soft_launch_monitoring.sql.
--   4. is_duplicate_email is always FALSE today: the website stores an email once,
--      so a second signup creates no row. The rule of the plan (only the first
--      signup counts) is still applied downstream.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.intermediate.int_site_signups` AS
WITH windows AS (
  -- An array, because BigQuery has no LEFT JOIN on a date range alone
  SELECT ARRAY_AGG(STRUCT(experiment_id, start_at, end_at)) AS windows
  FROM `nomad-503212.intermediate.int_site_experiments`
),
signups AS (
  SELECT
    s.*,
    (SELECT MAX(w.experiment_id)
     FROM UNNEST(x.windows) AS w
     WHERE s.created_at >= w.start_at
       AND s.created_at <  w.end_at
       AND (s.experiment_id IS NULL OR s.experiment_id = w.experiment_id)) AS window_experiment_id
  FROM `nomad-503212.staging.stg_waitlist_signups` AS s
  CROSS JOIN windows AS x
)
SELECT
  s.id                                                   AS signup_id,
  s.created_at,
  DATE(s.created_at, 'Europe/Madrid')                    AS created_date,
  s.visitor_id,
  s.experiment_id,
  s.variant,
  s.window_experiment_id,
  s.window_experiment_id IS NOT NULL                     AS is_in_window,
  s.consent_analytics,
  COALESCE(s.is_internal, FALSE)                         AS is_internal,
  s.is_duplicate_email,
  s.status,
  s.confirmed_at,
  s.unsubscribed_at,
  s.language                                             AS lang,
  s.country,
  s.child_age,
  s.main_use,
  s.first_accessory,
  s.landing_path,
  LOWER(s.utm_source)                                    AS utm_source,
  LOWER(s.utm_medium)                                    AS utm_medium,
  LOWER(s.utm_campaign)                                  AS utm_campaign,
  LOWER(s.utm_content)                                   AS utm_content,
  LOWER(s.utm_term)                                      AS utm_term,
  LOWER(s.referrer)                                      AS referrer_domain,
  CASE
    WHEN LOWER(s.utm_source) = 'survey'      THEN 'survey'
    WHEN LOWER(s.utm_campaign) = 'portfolio' THEN 'portfolio'
    WHEN s.utm_source IS NOT NULL            THEN CONCAT(LOWER(s.utm_source), ' / ', COALESCE(LOWER(s.utm_medium), '-'))
    WHEN s.referrer IS NOT NULL              THEN CONCAT('ref: ', LOWER(s.referrer))
    ELSE 'direct'
  END                                                    AS source_group
FROM signups AS s;
