-- =============================================================================
-- int_ga4_events
-- Source : nomad-503212.analytics_570326280.events_* (GA4 daily export)
-- Grain  : 1 row = 1 GA4 event
-- PII    : none. user_pseudo_id is a random cookie ID. The page address is cut to its
--          path, without the query string.
--
-- GA4 events with the parameters of the event contract (nomad-web
-- soft_launch_tracking_spec.md) as columns.
--
-- Logic
--   1. Starts on 2026-12-29: the export was linked that day and GA4 does not send
--      earlier days. For 2026-12-22 to 2026-12-28 only the GA4 reports exist.
--   2. Only finished days (events_YYYYMMDD), not the intraday tables.
--   3. Internal traffic is removed here as a second line of defence. The GA4 data
--      filter should already have removed it.
--   4. first_utm_* is the source of the user's first visit, the closest match to
--      the first touch stored in Supabase.
-- =============================================================================

CREATE OR REPLACE VIEW `nomad-503212.intermediate.int_ga4_events` AS
SELECT
  TIMESTAMP_MICROS(event_timestamp)                      AS event_at,
  PARSE_DATE('%Y%m%d', event_date)                       AS event_date,
  event_name,
  user_pseudo_id,
  (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS ga_session_id,
  (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'experiment_id') AS experiment_id,
  (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'variant') AS variant,
  (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'lang') AS lang,
  (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'cta_location') AS cta_location,
  (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'section_id') AS section_id,
  (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'form_location') AS form_location,
  (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'error_type') AS error_type,
  (SELECT COALESCE(value.string_value, CAST(value.int_value AS STRING)) = '1'
   FROM UNNEST(event_params) WHERE key = 'session_engaged') AS is_session_engaged,
  REGEXP_EXTRACT(
    (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'page_location'),
    r'^https?://[^/?#]+(/[^?#]*)')                       AS page_path,
  device.category                                        AS device_type,
  TIMESTAMP_MICROS(user_first_touch_timestamp)           AS first_seen_at,
  LOWER(traffic_source.source)                           AS first_utm_source,
  LOWER(traffic_source.name)                             AS first_utm_campaign
FROM `nomad-503212.analytics_570326280.events_*`
WHERE _TABLE_SUFFIX BETWEEN '20261229' AND '20991231'
  AND COALESCE((SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'traffic_type'), '') <> 'internal';
