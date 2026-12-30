-- =============================================================================
-- ga4_daily_events
-- Source : nomad-503212.intermediate.int_ga4_events
--          nomad-503212.intermediate.int_site_experiments
-- Grain  : 1 row = 1 day and event name (date, event_name)
-- PII    : none. Aggregated.
--
-- Daily GA4 event volumes for the monitoring page, never split by variant.
--
-- Logic
--   1. Events that mean a signup (waitlist_submit, and form_submit, which GA4 can
--      record by itself) have no row until outcomes_visible_from of the experiment
--      they fall in. A row with a hidden count would still show that there was at
--      least one.
--   2. Outside every experiment window they stay hidden.
--   3. users counts distinct users per day; do not add it up over days.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.marts.ga4_daily_events` AS
WITH windows AS (
  -- An array, because BigQuery has no LEFT JOIN on a date range alone
  SELECT ARRAY_AGG(STRUCT(experiment_id, start_at, end_at, outcomes_visible_from)) AS windows
  FROM `nomad-503212.intermediate.int_site_experiments`
)
SELECT
  e.event_date                     AS date,
  e.event_name,
  COUNT(*)                         AS events,
  COUNT(DISTINCT e.user_pseudo_id) AS users
FROM `nomad-503212.intermediate.int_ga4_events` AS e
CROSS JOIN windows AS x
WHERE e.event_name NOT IN ('waitlist_submit', 'form_submit')
  OR EXISTS (
    SELECT 1
    FROM UNNEST(x.windows) AS w
    WHERE e.event_at >= w.start_at
      AND e.event_at <  w.end_at
      AND w.outcomes_visible_from <= CURRENT_TIMESTAMP())
GROUP BY e.event_date, e.event_name;
