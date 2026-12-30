-- =============================================================================
-- int_site_experiments
-- Source : none, the values are written here
-- Grain  : 1 row = 1 experiment (experiment_id)
-- PII    : none.
--
-- Windows and variants of the website experiments. The other site views and the
-- analysis notebooks read them from here, so each date is written once.
--
-- Logic
--   1. start_at is inclusive, end_at exclusive (08_ab_test_plan.md section 6).
--      The windows never overlap.
--   2. The soft launch runs to its hard stop: the exit criterion of 300
--      visitors was not met on 2026-12-29.
--   3. hero_message_v1 has no dates until v2 of the plan fixes them. Until then
--      no visitor is in its window. Fill in both dates before the test starts.
--   4. outcomes_visible_from: before it, the monitoring marts hide the number of
--      signups. It is the end of the window, so nobody sees the outcome while
--      the experiment runs.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.intermediate.int_site_experiments` AS
SELECT
  'soft_launch_aa_v1'                                    AS experiment_id,
  'soft_launch'                                          AS phase,
  'A1'                                                   AS control_variant,
  'A2'                                                   AS test_variant,
  TIMESTAMP('2026-12-22 10:00:00', 'Europe/Madrid')      AS start_at,
  TIMESTAMP('2027-01-04 00:00:00', 'Europe/Madrid')      AS end_at,
  TIMESTAMP('2027-01-04 00:00:00', 'Europe/Madrid')      AS outcomes_visible_from
UNION ALL
SELECT
  'hero_message_v1',
  'ab_test',
  'A',
  'B',
  CAST(NULL AS TIMESTAMP),
  CAST(NULL AS TIMESTAMP),
  CAST(NULL AS TIMESTAMP);
