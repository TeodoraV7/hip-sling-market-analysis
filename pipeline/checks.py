"""Data checks on the loaded data, kept as history in marts.pipeline_data_checks.

One row per check and run. A failed critical check fails the job; a warning only shows.
Statuses: pass, fail, skipped (the data does not exist yet), error (the check itself broke).

No check computes a signup rate, and none reports a number of signups: the results are printed to
public logs and shown in Looker during the test. Only faulty rows and differences are counted.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import cached_property
from zoneinfo import ZoneInfo

from google.api_core.exceptions import NotFound
from google.cloud import bigquery

from pipeline import config
from pipeline.assignment import variant_for
from pipeline.config import (
    CHECKS_COLUMNS, CHECKS_TABLE, EXPERIMENTS, INTERMEDIATE, LOAD_LOG_TABLE, LOADED_AT, MARTS,
    PROJECT_ID, STAGING, TABLES,
)
from pipeline.load_supabase import (
    LoadAborted, check_email_columns, check_values, describe_error, load_rows,
)

MADRID = ZoneInfo("Europe/Madrid")  # time zone of the GA4 property and of the plan
MAX_EXPOSURE_AGE = timedelta(hours=24)
GA4_RATIO = (0.5, 1.1)  # GA4 / Supabase. Below 1 is normal: ad blockers stop GA4
GA4_RATIO_DAYS = 7
SRM_CHI2 = 6.635  # p < 0.01 with 1 degree of freedom, docs/08_ab_test_plan.md section 4


class Skipped(Exception):
    """The data a check needs does not exist yet."""


@dataclass(frozen=True)
class Result:
    ok: bool
    observed: str
    expected: str


class Data:
    """What the checks read. Everything is fetched once, on first use."""

    def __init__(self, client, now: datetime):
        self.client = client
        self.now = now
        self.today = now.astimezone(MADRID).date()
        self._tables = {}

    def staging(self, table: str):
        """(schema, rows) of a staging table."""
        if table not in self._tables:
            ref = self.client.get_table(f"{PROJECT_ID}.{STAGING}.{table}")
            self._tables[table] = ref.schema, [dict(r.items()) for r in self.client.list_rows(ref)]
        return self._tables[table]

    @property
    def exposures(self) -> list[dict]:
        return self.staging("stg_ab_exposures")[1]

    @cached_property
    def last_load(self) -> dict[str, dict]:
        """Latest load log row of each table."""
        rows = sorted(self.staging(LOAD_LOG_TABLE)[1], key=lambda row: row["run_at"])
        return {row["table"]: row for row in rows}

    def query(self, sql: str, params: dict | None = None) -> list[dict]:
        job_config = bigquery.QueryJobConfig(query_parameters=[
            bigquery.ScalarQueryParameter(name, "STRING", value)
            for name, value in (params or {}).items()])
        return [dict(r.items()) for r in self.client.query(sql, job_config=job_config).result()]

    @cached_property
    def ga4_days(self) -> list[str]:
        """Exported days, YYYYMMDD."""
        if config.GA4_DATASET is None:
            raise Skipped("GA4_DATASET is not set in pipeline/config.py")
        try:
            tables = [t.table_id for t in self.client.list_tables(f"{PROJECT_ID}.{config.GA4_DATASET}")]
        except NotFound:
            raise Skipped("the GA4 dataset does not exist yet") from None
        days = sorted(t.removeprefix("events_") for t in tables
                      if t.startswith("events_") and t.removeprefix("events_").isdigit())
        if not days:
            raise Skipped("GA4 has not exported a day yet")
        return days

    @cached_property
    def ga4(self) -> dict:
        days = self.ga4_days
        return self.query(GA4_SQL.format(events=f"{PROJECT_ID}.{config.GA4_DATASET}.events_*"), {
            "first_day": days[0], "last_day": days[-1], "ratio_from": days[-GA4_RATIO_DAYS:][0]})[0]

    @cached_property
    def sample_counts(self) -> list[dict]:
        return self.query(SAMPLE_RATIO_SQL)


# ab_exposure fires on every page load, Supabase keeps one row per visitor and experiment. To
# compare the two, a GA4 user counts once per experiment, on the day of the first exposure, and
# only if first seen since the export began: an earlier visitor's first exposure is not in it.
GA4_SQL = """
WITH events AS (
  SELECT
    event_date,
    event_name,
    user_pseudo_id,
    FORMAT_DATE('%Y%m%d', DATE(TIMESTAMP_MICROS(user_first_touch_timestamp), 'Europe/Madrid')) AS first_seen_day,
    (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'experiment_id') AS experiment_id,
    (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'variant')       AS variant,
    (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'traffic_type')  AS traffic_type
  FROM `{events}`
  WHERE _TABLE_SUFFIX BETWEEN @first_day AND @last_day
),
exposed_users AS (
  SELECT
    user_pseudo_id,
    experiment_id,
    MIN(event_date)         AS first_exposed_day,
    MIN(first_seen_day)     AS first_seen_day,
    COUNT(DISTINCT variant) AS n_variants
  FROM events
  WHERE event_name = 'ab_exposure' AND user_pseudo_id IS NOT NULL
  GROUP BY user_pseudo_id, experiment_id
)
SELECT
  (SELECT COUNT(*) FROM events WHERE traffic_type = 'internal') AS internal_events,
  (SELECT COUNT(*) FROM exposed_users WHERE n_variants > 1)     AS users_with_two_variants,
  (SELECT COUNT(*) FROM exposed_users
   WHERE first_seen_day >= @first_day AND first_exposed_day >= @ratio_from) AS new_exposed_users
"""

# The view comes with the site models (WP3). Its is_primary applies the exclusions of the plan.
SAMPLE_RATIO_SQL = f"""
SELECT experiment_id, variant, COUNT(*) AS visitors
FROM `{PROJECT_ID}.{INTERMEDIATE}.int_site_visitors`
WHERE is_primary AND is_in_window
GROUP BY experiment_id, variant
"""


def faulty(count: int) -> Result:
    return Result(count == 0, str(count), "0")


def row_count(table: str) -> Callable[[Data], Result]:
    def check(data: Data) -> Result:
        expected = "last load ok, 0 rows of difference"
        last = data.last_load.get(table)
        if last is None or last["status"] != "ok":
            return Result(False, f"last load {last['status'] if last else 'not found'}", expected)
        difference = len(data.staging(table)[1]) - last["source_rows"]
        return Result(difference == 0, f"last load ok, {difference} rows of difference", expected)
    return check


# get_table reports types by their legacy names, whatever name the load used
LEGACY_TYPES = {"INTEGER": "INT64", "BOOLEAN": "BOOL", "FLOAT": "FLOAT64"}


def schema(spec) -> Callable[[Data], Result]:
    def check(data: Data) -> Result:
        actual = {f.name: LEGACY_TYPES.get(f.field_type, f.field_type)
                  for f in data.staging(spec.table)[0]}
        expected = spec.columns | {LOADED_AT: "TIMESTAMP"}
        wrong = sorted(name for name in actual.keys() | expected.keys()
                       if actual.get(name) != expected.get(name))
        return Result(not wrong, f"different: {wrong}" if wrong else "as expected", "as expected")
    return check


def no_email(spec) -> Callable[[Data], Result]:
    def check(data: Data) -> Result:
        fields, rows = data.staging(spec.table)
        try:
            check_email_columns(spec, [f.name for f in fields])
            check_values(spec, rows)
        except LoadAborted as exc:
            return Result(False, str(exc), "none")
        return Result(True, "none", "none")
    return check


def not_empty(data: Data) -> Result:
    return Result(bool(data.exposures), "has rows" if data.exposures else "empty", "has rows")


def unique_exposure(data: Data) -> Result:
    counts = Counter((row["visitor_id"], row["experiment_id"]) for row in data.exposures)
    return faulty(sum(n > 1 for n in counts.values()))


def variant_allowed(data: Data) -> Result:
    return faulty(sum(
        row["variant"] not in EXPERIMENTS.get(row["experiment_id"], ()) for row in data.exposures))


def variant_recomputed(data: Data) -> Result:
    return faulty(sum(
        row["variant"] != variant_for(row["experiment_id"], row["visitor_id"])
        for row in data.exposures))


def supabase_checks(data: Data) -> Result:
    rows = data.staging("stg_supabase_data_quality")[1]
    critical = [row for row in rows if row["severity"] == "critical"]
    failed = sorted(row["check_name"] for row in critical if row["status"] != "pass")
    if not critical:
        return Result(False, "no critical checks found", "all pass")
    return Result(not failed, f"failed: {failed}" if failed else "all pass", "all pass")


def recent_exposure(data: Data) -> Result:
    exposed = [row["exposed_at"] for row in data.exposures if not row["is_internal"]]
    expected = f"<= {MAX_EXPOSURE_AGE / timedelta(hours=1):.0f} h ago"
    if not exposed:
        return Result(False, "none", expected)
    age = data.now - max(exposed)
    return Result(age <= MAX_EXPOSURE_AGE, f"{age / timedelta(hours=1):.1f} h ago", expected)


def ga4_yesterday(data: Data) -> Result:
    yesterday = f"{data.today - timedelta(days=1):%Y%m%d}"
    return Result(yesterday in data.ga4_days, f"latest {data.ga4_days[-1]}", f"{yesterday} present")


def ga4_internal(data: Data) -> Result:
    return faulty(data.ga4["internal_events"])


def ga4_two_variants(data: Data) -> Result:
    return faulty(data.ga4["users_with_two_variants"])


def ga4_ratio(data: Data) -> Result:
    days = set(data.ga4_days[-GA4_RATIO_DAYS:])

    def day(moment: datetime) -> str:
        return f"{moment.astimezone(MADRID):%Y%m%d}"

    supabase = sum(
        not row["is_internal"] and day(row["exposed_at"]) in days
        and day(row["first_seen_at"] or row["exposed_at"]) >= data.ga4_days[0]
        for row in data.exposures)
    if not supabase:
        raise Skipped("no new visitors in Supabase on the exported days")
    ratio = data.ga4["new_exposed_users"] / supabase
    low, high = GA4_RATIO
    return Result(low <= ratio <= high, f"{ratio:.2f} over {len(days)} days", f"{low} to {high}")


def sample_ratio(experiment_id: str) -> Callable[[Data], Result]:
    def check(data: Data) -> Result:
        try:
            rows = data.sample_counts
        except NotFound:
            raise Skipped("intermediate.int_site_visitors does not exist yet") from None
        counts = {r["variant"]: r["visitors"] for r in rows if r["experiment_id"] == experiment_id}
        a, b = (counts.get(variant, 0) for variant in EXPERIMENTS[experiment_id])
        if a + b == 0:
            raise Skipped("no visitors yet")
        chi2 = (a - b) ** 2 / (a + b)
        return Result(chi2 <= SRM_CHI2, f"chi-square {chi2:.2f}", f"<= {SRM_CHI2}")
    return check


@dataclass(frozen=True)
class Check:
    layer: str
    name: str
    severity: str  # critical or warning
    run: Callable[[Data], Result]
    note: str


CHECKS = (
    *(Check("staging", f"{s.table}_row_count", "critical", row_count(s.table),
            "The table holds every row its last load read from Supabase.") for s in TABLES),
    *(Check("staging", f"{s.table}_schema", "critical", schema(s),
            "Columns and types are the ones in pipeline/config.py.") for s in TABLES),
    *(Check("staging", f"{s.table}_no_email", "critical", no_email(s),
            "No column or value looks like an email address.") for s in TABLES),
    Check("staging", "exposures_not_empty", "critical", not_empty,
          "An empty table usually means that the exporter role lost its access."),
    Check("staging", "exposure_unique", "critical", unique_exposure,
          "Visitors with more than one exposure in an experiment."),
    Check("staging", "variant_allowed", "critical", variant_allowed,
          "Exposures whose variant does not belong to their experiment."),
    Check("staging", "variant_matches_hash", "critical", variant_recomputed,
          "Exposures whose variant is not the one FNV-1a gives for the visitor."),
    Check("supabase", "supabase_critical_checks", "critical", supabase_checks,
          "Critical checks of analytics.v_data_quality, on the data as collected."),
    Check("staging", "recent_exposure", "warning", recent_exposure,
          "Latest external exposure. A tracking fault, or simply no consenting visitors."),
    Check("ga4", "ga4_yesterday_exported", "warning", ga4_yesterday,
          "GA4 can deliver a day late."),
    Check("ga4", "ga4_no_internal_events", "warning", ga4_internal,
          "The internal traffic filter should remove these before the export."),
    Check("ga4", "ga4_supabase_ratio", "warning", ga4_ratio,
          f"New exposed users in GA4 / Supabase, last {GA4_RATIO_DAYS} exported days together."),
    Check("ga4", "ga4_one_variant_per_user", "warning", ga4_two_variants,
          "GA4 users seen with more than one variant of an experiment."),
    *(Check("experiment", f"{e}_sample_ratio", "warning", sample_ratio(e),
            "Visitors per variant in the primary population. Diagnostic only, not part of the verdict.")
      for e in EXPERIMENTS),
)


def run_checks(client, dry_run: bool = False, now: datetime | None = None) -> bool:
    """Run every check and append the results. Returns True when no critical check failed."""
    data = Data(client, now or datetime.now(timezone.utc))
    rows = []
    for check in CHECKS:
        row = {"run_at": data.now.isoformat(), "layer": check.layer, "check_name": check.name,
               "severity": check.severity, "observed": None, "expected": None, "note": check.note}
        try:
            result = check.run(data)
            row |= {"status": "pass" if result.ok else "fail",
                    "observed": result.observed, "expected": result.expected}
        except Skipped as exc:
            row |= {"status": "skipped", "observed": str(exc)}
        except Exception as exc:
            # The type only: the message can quote values, and this row goes to marts
            row |= {"status": "error", "observed": type(exc).__name__}
            print(f"{check.name}: {describe_error(exc)}")
        rows.append(row)
        print(f"[{check.severity}] {check.name}: {row['status']} ({row['observed']})")

    if not dry_run:
        load_rows(client, CHECKS_TABLE, CHECKS_COLUMNS, rows, "WRITE_APPEND", dataset=MARTS)
    blocking = [r for r in rows if r["severity"] == "critical" and r["status"] in ("fail", "error")]
    print(f"checks: {len(rows)} run, {len(blocking)} critical failed")
    return not blocking
