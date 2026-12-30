-- =============================================================================
-- site_daily_consent
-- Source : nomad-503212.intermediate.int_site_consent
-- Grain  : 1 row = 1 day and experiment window (date, experiment_id)
-- PII    : none. Aggregated.
--
-- Cookie consent decisions per day, for the monitoring page. External decisions
-- inside an experiment window only. They have no source group, so they are not in
-- site_daily_traffic.
--
-- For a rate over several days, use SUM(accepted) / SUM(decisions), not the
-- average of accept_rate.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.marts.site_daily_consent` AS
SELECT
  created_date                                           AS date,
  window_experiment_id                                   AS experiment_id,
  COUNTIF(decision = 'accept')                           AS accepted,
  COUNTIF(decision = 'reject')                           AS rejected,
  COUNT(*)                                               AS decisions,
  SAFE_DIVIDE(COUNTIF(decision = 'accept'), COUNT(*))    AS accept_rate
FROM `nomad-503212.intermediate.int_site_consent`
WHERE is_in_window AND NOT is_internal
GROUP BY created_date, window_experiment_id;
