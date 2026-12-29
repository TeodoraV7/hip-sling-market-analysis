"""Every check can pass and fail, and nothing that is written or printed counts signups."""

import copy
from datetime import datetime, timedelta, timezone

import pytest
from google.cloud import bigquery

from pipeline import config
from pipeline.assignment import fnv1a32, variant_for
from pipeline.checks import CHECKS, run_checks
from pipeline.config import LOAD_LOG_COLUMNS, LOADED_AT, TABLES
from pipeline.load_supabase import load_rows, run_load

NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)
VISITORS = {
    "00000000-0000-4000-8000-000000000000": "A2",
    "11111111-1111-4111-8111-111111111111": "A1",
    "3f2a9c1e-5b7d-4e8a-9c21-7d4e5f6a8b90": "A1",
}
GA4_ANSWER = {"internal_events": 0, "users_with_two_variants": 0, "new_exposed_users": 2}


def at(days_ago=0.0):
    return (NOW - timedelta(days=days_ago)).isoformat()


@pytest.fixture
def good():
    """Rows of a healthy load, by table."""
    data = {spec.table: [] for spec in TABLES}
    for i, (visitor, variant) in enumerate(VISITORS.items()):
        data["stg_ab_exposures"].append({
            "id": i, "visitor_id": visitor, "experiment_id": "soft_launch_aa_v1", "variant": variant,
            "exposed_at": at(0.1 + i), "first_seen_at": at(0.1 + i), "is_internal": False})
    data["stg_waitlist_signups"] = [{"id": f"s{i}", "utm_source": "instagram"} for i in range(4321)]
    data["stg_cookie_consent"] = [{"id": 1, "decision": "accept"}]
    data["stg_supabase_data_quality"] = [
        {"check_name": "duplicate_exposure", "severity": "critical", "status": "pass"},
        {"check_name": "no_recent_exposure", "severity": "warning", "status": "fail"}]
    return data


@pytest.fixture
def run(fake_bigquery):
    """Load the rows as the loader does, run the checks, return (ok, {check: row}, client)."""
    def _run(data, log=None, **fake):
        client = fake_bigquery(**fake)
        for spec in TABLES:
            columns = spec.columns | {LOADED_AT: "TIMESTAMP"}
            load_rows(client, spec.table, columns,
                      [dict.fromkeys(columns) | row for row in data[spec.table]], "WRITE_TRUNCATE")
        entries = {spec.table: {"run_at": at(), "table": spec.table, "status": "ok",
                                "source_rows": len(data[spec.table])} for spec in TABLES}
        for table, change in (log or {}).items():
            entries[table] |= change
        old = [{**entry, "run_at": at(1), "source_rows": 0, "status": "failed"} for entry in entries.values()]
        load_rows(client, "stg_load_log", LOAD_LOG_COLUMNS, [*entries.values(), *old], "WRITE_APPEND")
        ok = run_checks(client, now=NOW)
        return ok, {r["check_name"]: r for r in client.loads["pipeline_data_checks"].rows}, client
    return _run


def test_healthy_load_passes(good, run, capsys):
    ok, rows, client = run(good)
    assert ok
    assert {r["status"] for r in rows.values() if r["severity"] == "critical"} == {"pass"}
    assert {name for name, r in rows.items() if r["status"] == "skipped"} == {
        "ga4_yesterday_exported", "ga4_no_internal_events", "ga4_supabase_ratio",
        "ga4_one_variant_per_user", "soft_launch_aa_v1_sample_ratio", "hero_message_v1_sample_ratio"}
    load = client.loads["pipeline_data_checks"]
    assert load.table_id == "nomad-503212.marts.pipeline_data_checks"
    assert load.config.write_disposition == "WRITE_APPEND"
    assert len(rows) == len(CHECKS)  # names are unique
    # The number of signups appears nowhere
    assert "4321" not in str(load.rows) + capsys.readouterr().out


def _set(table, index, **values):
    return lambda data: data[table][index].update(values)


@pytest.mark.parametrize("check, damage", [
    ("exposure_unique", lambda d: d["stg_ab_exposures"].append(dict(d["stg_ab_exposures"][0]))),
    ("variant_allowed", _set("stg_ab_exposures", 0, variant="B")),
    ("variant_allowed", _set("stg_ab_exposures", 0, experiment_id="unknown")),
    ("variant_matches_hash", _set("stg_ab_exposures", 0, variant="A1")),
    ("exposures_not_empty", lambda d: d["stg_ab_exposures"].clear()),
    ("stg_waitlist_signups_no_email", _set("stg_waitlist_signups", 0, utm_source="ana@example.com")),
    ("supabase_critical_checks", _set("stg_supabase_data_quality", 0, status="fail")),
    ("supabase_critical_checks", lambda d: d["stg_supabase_data_quality"].clear()),
])
def test_critical_faults_fail_the_run(good, run, capsys, check, damage):
    damage(good)
    ok, rows, _ = run(good)
    assert not ok and rows[check]["status"] == "fail"
    assert "ana@" not in str(rows) + capsys.readouterr().out


@pytest.mark.parametrize("change", [{"source_rows": 5}, {"status": "aborted_email", "source_rows": None}])
def test_row_count_uses_the_latest_load(good, run, change):
    ok, rows, _ = run(good, log={"stg_cookie_consent": change})
    assert not ok and rows["stg_cookie_consent_row_count"]["status"] == "fail"
    assert rows["stg_ab_exposures_row_count"]["status"] == "pass"


def test_changed_schema_fails_and_still_looks_for_emails(good, run, fake_bigquery, monkeypatch):
    good["stg_cookie_consent"][0]["lang"] = "ana@example.com"
    _, _, client = run(good)
    schema = client.loads["stg_cookie_consent"].config
    schema.schema = [f for f in schema.schema if f.name != "decision"] + [
        bigquery.SchemaField("decision", "INT64"), bigquery.SchemaField("extra", "STRING")]
    assert not run_checks(client, now=NOW)
    rows = {r["check_name"]: r for r in client.loads["pipeline_data_checks"].rows}
    assert rows["stg_cookie_consent_schema"]["observed"] == "different: ['decision', 'extra']"
    assert rows["stg_cookie_consent_no_email"]["status"] == "fail"


def test_stale_exposures_only_warn_and_internal_ones_do_not_count(good, run):
    for row in good["stg_ab_exposures"][1:]:
        row["is_internal"] = False
    good["stg_ab_exposures"][0]["is_internal"] = True
    ok, rows, _ = run(good)
    assert ok and rows["recent_exposure"]["status"] == "fail"
    assert rows["recent_exposure"]["observed"] == "26.4 h ago"


@pytest.mark.parametrize("tables, answer, failing", [
    (["events_20261227", "events_20261228"], {}, set()),
    (["events_20261227"], {"new_exposed_users": 1}, {"ga4_yesterday_exported"}),
    (["events_20261227", "events_20261228"], {"new_exposed_users": 0}, {"ga4_supabase_ratio"}),
    (["events_20261227", "events_20261228"], {"new_exposed_users": 3}, {"ga4_supabase_ratio"}),
    (["events_20261227", "events_20261228", "events_intraday_20261229"],
     {"internal_events": 2, "users_with_two_variants": 1},
     {"ga4_no_internal_events", "ga4_one_variant_per_user"}),
])
def test_ga4_checks_only_warn(good, run, monkeypatch, tables, answer, failing):
    # Two of the three visitors were first exposed on the exported days, 27 and 28 December
    monkeypatch.setattr(config, "GA4_DATASET", "analytics_1")
    ok, rows, _ = run(good, ga4_tables=tables, answers={"ab_exposure": [GA4_ANSWER | answer]})
    assert ok
    ga4 = {name: r["status"] for name, r in rows.items() if r["layer"] == "ga4"}
    assert {name for name, status in ga4.items() if status == "fail"} == failing
    assert set(ga4.values()) <= {"pass", "fail"}


@pytest.mark.parametrize("a1, a2, status", [(150, 150, "pass"), (172, 128, "pass"), (175, 125, "fail")])
def test_sample_ratio(good, run, a1, a2, status):
    counts = [{"experiment_id": "soft_launch_aa_v1", "variant": v, "visitors": n}
              for v, n in (("A1", a1), ("A2", a2))]
    ok, rows, _ = run(good, answers={"int_site_visitors": counts})
    assert ok and rows["soft_launch_aa_v1_sample_ratio"]["status"] == status
    assert rows["hero_message_v1_sample_ratio"]["status"] == "skipped"


def test_a_broken_critical_check_fails_the_run(good, run, monkeypatch):
    good["stg_ab_exposures"][0]["visitor_id"] = None
    monkeypatch.setattr("pipeline.checks.variant_for", lambda *_: 1 / 0)
    ok, rows, _ = run(good)
    assert not ok and rows["variant_matches_hash"]["status"] == "error"
    assert rows["variant_matches_hash"]["observed"] == "ZeroDivisionError"


def test_dry_run_writes_nothing(good, run):
    _, _, client = run(copy.deepcopy(good))
    del client.loads["pipeline_data_checks"]
    assert run_checks(client, dry_run=True, now=NOW)
    assert "pipeline_data_checks" not in client.loads


def test_fnv1a_vectors():
    """docs/soft_launch_tracking_spec.md section 4 in nomad-web."""
    assert fnv1a32("a") == 0xE40C292C and fnv1a32("foobar") == 0xBF9CF968
    assert [fnv1a32(f"soft_launch_aa_v1:{v}") for v in VISITORS] == [568656982, 48412224, 485320662]
    assert {v: variant_for("soft_launch_aa_v1", v) for v in VISITORS} == VISITORS


def test_checks_pass_on_a_real_load(database, fake_bigquery):
    """Supabase views -> loader -> checks, with the types Postgres returns."""
    db, url = database
    for visitor, variant in VISITORS.items():
        db.execute(
            "insert into ab_exposures (visitor_id, experiment_id, variant, lang, device_type)"
            " values (%s, 'soft_launch_aa_v1', %s, 'en', 'mobile')", [visitor, variant])
    client = fake_bigquery()
    assert run_load(url, client)
    assert run_checks(client)
