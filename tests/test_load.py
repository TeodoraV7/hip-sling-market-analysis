"""The loader against the real nomad-web schema, read with the real analytics_exporter role."""

import json

import pytest

from pipeline.config import LOAD_LOG_COLUMNS, LOADED_AT, TABLES
from pipeline.load_supabase import run_load

VISITOR = "11111111-1111-4111-8111-111111111111"


@pytest.fixture
def seeded(database):
    db, url = database
    db.execute(
        "insert into ab_exposures (visitor_id, experiment_id, variant, lang, device_type, utm_source)"
        " values (%s, 'soft_launch_aa_v1', 'A1', 'en', 'mobile', 'instagram')", [VISITOR])
    db.execute("select join_waitlist(%s)", [json.dumps({
        "email": "ana@example.com", "country": "ES", "language": "en", "visitor_id": VISITOR,
        "experiment_id": "soft_launch_aa_v1", "variant": "A1", "consent_analytics": True})])
    db.execute("insert into cookie_consent_log (decision, lang) values ('accept', 'en'), ('reject', 'es')")
    return db, url


def statuses(bq):
    return {row["table"]: row["status"] for row in bq.loads["stg_load_log"].rows}


def test_full_snapshot_of_every_view(seeded, fake_bigquery):
    bq = fake_bigquery()
    assert run_load(seeded[1], bq)
    for spec in TABLES:
        load = bq.loads[spec.table]
        assert load.table_id == f"nomad-503212.staging.{spec.table}"
        assert load.config.write_disposition == "WRITE_TRUNCATE"
        assert load.config.autodetect is False
        expected = [*spec.columns, LOADED_AT]
        assert [f.name for f in load.config.schema] == expected
        assert all(list(row) == expected for row in load.rows)
    assert "ana@example.com" not in json.dumps([load.rows for load in bq.loads.values()])

    exposure = bq.loads["stg_ab_exposures"].rows[0]
    assert exposure["visitor_id"] == VISITOR and exposure["is_internal"] is False
    assert len(bq.loads["stg_cookie_consent"].rows) == 2


def test_config_types_match_postgres(database):
    """A wrong type in config.py would only show up as a failed BigQuery load."""
    types = {"uuid": "STRING", "text": "STRING", "bigint": "INT64", "boolean": "BOOL",
             "timestamp with time zone": "TIMESTAMP"}
    for spec in TABLES:
        actual = database[0].execute(
            "select column_name, data_type from information_schema.columns"
            " where table_schema = 'analytics' and table_name = %s order by ordinal_position",
            [spec.source_view]).fetchall()
        assert {name: types[type_] for name, type_ in actual} == spec.columns


def test_load_log(seeded, fake_bigquery):
    bq = fake_bigquery()
    run_load(seeded[1], bq)
    log = bq.loads["stg_load_log"]
    assert log.config.write_disposition == "WRITE_APPEND"
    assert [f.name for f in log.config.schema] == list(LOAD_LOG_COLUMNS)
    assert [row["table"] for row in log.rows] == [spec.table for spec in TABLES]
    assert all(row["status"] == "ok" and row["loaded_rows"] == row["source_rows"] for row in log.rows)
    assert len({row["run_at"] for row in log.rows}) == 1


def test_email_in_a_utm_stops_only_that_table(seeded, fake_bigquery, capsys):
    seeded[0].execute("update ab_exposures set utm_source = 'ana@example.com'")
    bq = fake_bigquery()
    assert not run_load(seeded[1], bq)
    assert "stg_ab_exposures" not in bq.loads  # the previous snapshot stays
    assert statuses(bq) == {
        "stg_ab_exposures": "aborted_email", "stg_waitlist_signups": "ok",
        "stg_cookie_consent": "ok", "stg_supabase_data_quality": "ok"}
    assert "ana@" not in capsys.readouterr().out


def test_no_exposures_does_not_replace_staging(database, fake_bigquery):
    bq = fake_bigquery()
    assert not run_load(database[1], bq)
    assert "stg_ab_exposures" not in bq.loads
    assert statuses(bq)["stg_ab_exposures"] == "aborted_empty"
    assert statuses(bq)["stg_waitlist_signups"] == "ok"


def test_lost_grant_stops_only_that_table(seeded, fake_bigquery):
    seeded[0].execute("revoke select on analytics.v_exposures from analytics_exporter")
    bq = fake_bigquery()
    assert not run_load(seeded[1], bq)
    assert statuses(bq)["stg_ab_exposures"] == "failed"
    assert statuses(bq)["stg_cookie_consent"] == "ok"


def test_row_mismatch_fails(seeded, fake_bigquery):
    bq = fake_bigquery(short=["stg_cookie_consent"])
    assert not run_load(seeded[1], bq)
    assert statuses(bq)["stg_cookie_consent"] == "row_mismatch"


def test_dry_run_writes_nothing_and_hides_the_signup_count(seeded, capsys):
    assert run_load(seeded[1], None)
    out = capsys.readouterr().out
    assert "stg_ab_exposures: dry_run, 1 rows" in out
    assert "stg_waitlist_signups: dry_run\n" in out


def test_all_views_are_read_from_one_snapshot(seeded, fake_bigquery, monkeypatch):
    """Rows added while the job reads must not appear in the later tables."""
    from pipeline import load_supabase
    read_view = load_supabase.read_view

    def read_then_insert(conn, spec):
        result = read_view(conn, spec)
        seeded[0].execute("insert into cookie_consent_log (decision) values ('accept')")
        return result

    monkeypatch.setattr(load_supabase, "read_view", read_then_insert)
    bq = fake_bigquery()
    assert run_load(seeded[1], bq)
    assert len(bq.loads["stg_cookie_consent"].rows) == 2
