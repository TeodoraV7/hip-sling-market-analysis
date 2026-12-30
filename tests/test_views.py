"""The site views, run on synthetic rows in DuckDB.

sqlglot translates the BigQuery SQL, so this tests the logic, not that BigQuery accepts the SQL:
`python -m pipeline.deploy_views --dry-run` does that.
"""

import re
from datetime import datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import duckdb
import pytest
import sqlglot

from pipeline import deploy_views
from pipeline.config import EXPERIMENTS, GA4_DATASET, LOADED_AT, REPO_ROOT, TABLES
from pipeline.deploy_views import VIEWS, deploy, read_sql

MADRID = ZoneInfo("Europe/Madrid")
DURING, AFTER = datetime(2026, 12, 31, 12, tzinfo=MADRID), datetime(2027, 1, 5, 12, tzinfo=MADRID)
AA = "soft_launch_aa_v1"
AB = "hero_message_v1"


def madrid(day, hour=12, minute=0, month=12):
    return datetime(2027 if month < 12 else 2026, month, day, hour, minute, tzinfo=MADRID)


@pytest.fixture
def site():
    """site(now, exposures, signups, consent, ga4, hero_window) -> query function."""
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    for schema in ("staging", "intermediate", "marts", "ga4"):
        con.execute(f"CREATE SCHEMA {schema}")

    def build(now=DURING, exposures=(), signups=(), consent=(), ga4=(), hero_window=None):
        rows = {"stg_ab_exposures": exposures, "stg_waitlist_signups": signups,
                "stg_cookie_consent": consent}
        for spec in TABLES:
            types = {"INT64": "BIGINT", "STRING": "VARCHAR", "BOOL": "BOOLEAN", "TIMESTAMP": "TIMESTAMPTZ"}
            columns = spec.columns | {LOADED_AT: "TIMESTAMP"}
            con.execute(f"CREATE TABLE staging.{spec.table} ("
                        + ", ".join(f'"{c}" {types[t]}' for c, t in columns.items()) + ")")
            for row in rows.get(spec.table, ()):
                con.execute(f"INSERT INTO staging.{spec.table} ({', '.join(row)}) VALUES "
                            f"({', '.join('?' * len(row))})", list(row.values()))
        con.execute("""CREATE TABLE ga4.events (_table_suffix VARCHAR, event_timestamp BIGINT,
            event_date VARCHAR, event_name VARCHAR, user_pseudo_id VARCHAR,
            user_first_touch_timestamp BIGINT, device STRUCT(category VARCHAR),
            traffic_source STRUCT(source VARCHAR, name VARCHAR),
            event_params STRUCT(key VARCHAR, value STRUCT(string_value VARCHAR, int_value BIGINT))[])""")
        con.executemany("INSERT INTO ga4.events VALUES (?,?,?,?,?,?,?,?,?)", ga4 or [ga4_event("x", "u0", "page_view")])

        for dataset, name in VIEWS:
            sql = read_sql(dataset, name)
            if name == "int_site_experiments" and hero_window:
                for moment in (*hero_window, hero_window[1]):
                    sql = sql.replace("CAST(NULL AS TIMESTAMP)", f"TIMESTAMP('{moment}', 'Europe/Madrid')", 1)
            sql = sql.replace("CURRENT_TIMESTAMP()", f"TIMESTAMP('{now.astimezone(timezone.utc):%Y-%m-%d %H:%M:%S}+00')")
            sql = sql.replace(f"`nomad-503212.{GA4_DATASET}.events_*`", "`ga4.events`").replace("nomad-503212.", "")
            # DuckDB names the alias of an unnested struct, BigQuery its fields
            sql = re.sub(r"SELECT (.*?)\s+FROM UNNEST\(event_params\) WHERE key = ", lambda m:
                         "SELECT " + m[1].replace("value.", "p.value.") + " FROM UNNEST(event_params) AS p WHERE p.key = ", sql)
            tree = sqlglot.parse_one(sql, read="bigquery")
            # COUNTIF without a match is 0 in BigQuery and NULL in DuckDB
            for count in list(tree.find_all(sqlglot.exp.CountIf)):
                count.replace(sqlglot.exp.func("COALESCE", count.copy(), sqlglot.exp.Literal.number(0)))
            con.execute(tree.sql(dialect="duckdb"))

        def query(sql):
            cursor = con.execute(sql)
            names = [c[0] for c in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]
        return query
    return build


def exposure(visitor, at=madrid(23), variant="A1", experiment=AA, **other):
    return {"visitor_id": visitor, "experiment_id": experiment, "variant": variant,
            "exposed_at": at, "first_seen_at": at, "is_internal": False} | other


def signup(id_, visitor=None, at=madrid(23, 13), **other):
    own = {"visitor_id": visitor, "experiment_id": AA, "variant": "A1"} if visitor else {}
    return {"id": id_, "created_at": at, "is_internal": False, "is_duplicate_email": False} | own | other


def ga4_event(suffix, user, name, at=madrid(29), first_seen=None, source=None, campaign=None, **params):
    micros = lambda moment: int(moment.timestamp() * 1e6)
    day = f"{at:%Y%m%d}"
    values = [{"key": k, "value": {"string_value": v if isinstance(v, str) else None,
                                   "int_value": v if isinstance(v, int) else None}}
              for k, v in params.items()]
    return (suffix or day, micros(at), day, name, user, micros(first_seen or at),
            {"category": "mobile"}, {"source": source, "name": campaign}, values)


def by(rows, key):
    return {row[key]: row for row in rows}


# --- files ---

def test_files_and_list_agree():
    """Every site view is deployed, after the views it reads, and the file is named after it."""
    listed = [f"{d}.{n}" for d, n in VIEWS]
    files = {f"{p.parent.name}.{p.stem}" for d in ("intermediate", "marts")
             for p in (REPO_ROOT / "sql" / d).glob("*.sql") if re.search("site_|ga4_", p.stem)}
    assert files == set(listed)
    for position, (dataset, name) in enumerate(VIEWS):
        body = read_sql(dataset, name).split("CREATE OR REPLACE VIEW")[1]
        reads = set(re.findall(r"`nomad-503212\.((?:intermediate|marts)\.\w+)`", body)) - {listed[position]}
        assert reads <= set(listed[:position]), name
        assert GA4_DATASET in body or name != "int_ga4_events"


def test_no_left_join_on_a_range_alone():
    """BigQuery rejects an outer join without an equality; DuckDB accepts it."""
    for dataset, name in VIEWS:
        for join in sqlglot.parse_one(read_sql(dataset, name), read="bigquery").find_all(sqlglot.exp.Join):
            if join.side:
                assert list(join.args["on"].find_all(sqlglot.exp.EQ)), name


def test_experiments_match_the_config(site):
    rows = site()("SELECT * FROM intermediate.int_site_experiments")
    assert {r["experiment_id"]: (r["control_variant"], r["test_variant"]) for r in rows} == EXPERIMENTS
    assert by(rows, "experiment_id")[AA]["start_at"] == madrid(22, 10)


# --- visitors and signups ---

def test_exclusions(site):
    query = site(exposures=[
        exposure("plain", utm_source="Instagram", utm_medium="Social"),
        exposure("survey", utm_source="Survey", utm_campaign="soft_launch"),
        exposure("portfolio", utm_source="linkedin", utm_campaign="Portfolio"),
        exposure("internal", is_internal=True),
        exposure("ref", referrer_domain="Example.org"),
        exposure("before", at=madrid(22, 9, 59)), exposure("first", at=madrid(22, 10)),
        exposure("last", at=madrid(3, 23, 59, month=1)), exposure("end", at=madrid(4, 0, month=1)),
    ])
    rows = by(query("SELECT * FROM intermediate.int_site_visitors"), "visitor_id")
    assert {v for v, r in rows.items() if not r["is_primary"]} == {"survey", "portfolio", "internal"}
    assert {v for v, r in rows.items() if not r["is_in_window"]} == {"before", "end"}
    assert [rows[v]["source_group"] for v in ("plain", "survey", "portfolio", "ref", "first")] == [
        "instagram / social", "survey", "portfolio", "ref: example.org", "direct"]
    assert str(rows["last"]["exposed_date"]) == "2027-01-03"


def test_returning_visitors_are_excluded_from_the_ab_test_only(site):
    query = site(hero_window=("2027-01-18 10:00:00", "2027-02-15 00:00:00"), exposures=[
        exposure("back", madrid(24)),
        exposure("back", madrid(20, month=1), "B", AB, first_seen_at=madrid(24)),
        exposure("new", madrid(20, month=1), "A", AB)])
    rows = query("SELECT * FROM intermediate.int_site_visitors")
    assert {(r["visitor_id"], r["experiment_id"]): r["is_primary"] for r in rows} == {
        ("back", AA): True, ("back", AB): False, ("new", AB): True}
    assert all(r["is_in_window"] for r in rows)


def test_nobody_is_in_a_window_without_dates(site):
    query = site(exposures=[exposure("v", madrid(12, month=1), "A", AB)])
    assert query("SELECT is_in_window, is_primary FROM intermediate.int_site_visitors") == [
        {"is_in_window": False, "is_primary": True}]


def test_signed_up(site):
    visitors = ["yes", "twice", "no", "internal", "duplicate", "late", "other"]
    query = site(exposures=[exposure(v) for v in visitors], signups=[
        signup("1", "yes"), signup("2", "twice"), signup("3", "twice", madrid(24)),
        signup("4", "internal", is_internal=True), signup("5", "duplicate", is_duplicate_email=True),
        signup("6", "late", madrid(4, 0, month=1)), signup("7", "other", experiment_id=AB), signup("8")])
    rows = by(query("SELECT * FROM intermediate.int_site_visitors"), "visitor_id")
    assert len(rows) == len(visitors)
    assert {v for v, r in rows.items() if r["signed_up"]} == {"yes", "twice"}
    assert rows["twice"]["first_signup_at"] == madrid(23, 13)
    signups = by(query("SELECT * FROM intermediate.int_site_signups"), "signup_id")
    assert signups["8"]["window_experiment_id"] == AA and signups["8"]["experiment_id"] is None
    assert not signups["6"]["is_in_window"] and not signups["7"]["is_in_window"]


# --- monitoring marts ---

SIGNUPS = [signup("1", "a"), signup("2", utm_source="facebook"), signup("3", is_internal=True)]


@pytest.mark.parametrize("now, expected", [
    # Before the end: no count, and no row for the source that has a signup only
    (DURING, {"direct": (2, 2, None), "survey": (1, 0, None)}),
    (AFTER, {"direct": (2, 2, 1), "survey": (1, 0, 0), "facebook / -": (0, 0, 1)}),
])
def test_daily_traffic_hides_signups_until_the_end(site, now, expected):
    query = site(now, signups=SIGNUPS, exposures=[
        exposure("a"), exposure("b", variant="A2"), exposure("s", utm_source="survey"),
        exposure("i", is_internal=True)])
    rows = by(query("SELECT * FROM marts.site_daily_traffic"), "source_group")
    assert {k: (r["enrolled_visitors"], r["primary_visitors"], r["signups"]) for k, r in rows.items()} == expected


def test_daily_consent(site):
    query = site(consent=[
        {"id": i, "decision": d, "created_at": at, "is_internal": internal} for i, (d, at, internal) in enumerate([
            ("accept", madrid(23), False), ("accept", madrid(23), False), ("reject", madrid(23), False),
            ("reject", madrid(23), True), ("accept", madrid(21), False)])])
    row, = query("SELECT * FROM marts.site_daily_consent")
    assert (row["accepted"], row["rejected"], row["decisions"]) == (2, 1, 3)
    assert row["accept_rate"] == pytest.approx(2 / 3)


def test_sample_ratio_is_cumulative(site):
    query = site(exposures=[exposure(f"a{i}", madrid(23)) for i in range(20)]
                 + [exposure(f"b{i}", madrid(25), "A2") for i in range(8)]
                 + [exposure("s", utm_source="survey")])
    rows = by(query("SELECT * FROM marts.site_sample_ratio ORDER BY date"), "date")
    rows = {str(day): r for day, r in rows.items()}
    assert list(rows)[0] == "2026-12-22" and list(rows)[-1] == "2026-12-31" and len(rows) == 10
    assert rows["2026-12-22"]["visitors"] == 0 and rows["2026-12-22"]["chi_square"] is None
    assert not rows["2026-12-22"]["is_srm_flagged"] and rows["2026-12-24"]["is_srm_flagged"]
    assert rows["2026-12-31"]["chi_square"] == pytest.approx(144 / 28)
    assert not rows["2026-12-31"]["is_srm_flagged"]


def test_sample_ratio_ends_with_the_window(site):
    rows = site(AFTER)("SELECT MAX(date) AS last_day FROM marts.site_sample_ratio")
    assert str(rows[0]["last_day"]) == "2027-01-03"


# --- GA4 ---

OWN = {"experiment_id": AA, "variant": "A1", "ga_session_id": 1}
GA4 = [
    ga4_event(None, "u1", "session_start", ga_session_id=1),
    ga4_event(None, "u1", "ab_exposure", **OWN, page_location="https://hipnomad.com/en?email=x#top"),
    ga4_event(None, "u1", "cta_click", **OWN, cta_location="hero"),
    ga4_event(None, "u1", "section_view", **OWN, section_id="waitlist"),
    ga4_event(None, "u1", "waitlist_submit", **OWN),
    ga4_event(None, "u1", "user_engagement", ga_session_id=1, session_engaged="1"),
    ga4_event(None, "u1", "user_engagement", ga_session_id=2, session_engaged=0),
    ga4_event(None, "u2", "section_view", **OWN, section_id="hero"),
    ga4_event(None, "u2", "ab_exposure", **OWN | {"variant": "A2"}),
    ga4_event(None, "u3", "ab_exposure", **OWN, source="Survey"),
    ga4_event(None, "qa", "ab_exposure", **OWN, traffic_type="internal"),
    ga4_event("intraday_20261230", "u4", "ab_exposure", **OWN),
    ga4_event(None, "u5", "page_view"),
]


def test_ga4_events(site):
    query = site(ga4=GA4)
    rows = query("SELECT * FROM intermediate.int_ga4_events")
    assert {r["user_pseudo_id"] for r in rows} == {"u1", "u2", "u3", "u5"}
    first = next(r for r in rows if r["page_path"])
    assert first["page_path"] == "/en" and first["ga_session_id"] == 1
    assert first["event_at"].replace(tzinfo=timezone.utc) == madrid(29) and str(first["event_date"]) == "2026-12-29"


def test_ga4_users(site):
    rows = site(ga4=GA4)("SELECT * FROM intermediate.int_ga4_users ORDER BY user_pseudo_id, variant")
    assert [(r["user_pseudo_id"], r["variant"], r["n_variants"]) for r in rows] == [
        ("u1", "A1", 1), ("u2", "A1", 2), ("u2", "A2", 2), ("u3", "A1", 1)]
    u1, u2, _, u3 = rows
    assert (u1["sessions"], u1["engaged_sessions"]) == (2, 1)
    assert u1["has_cta_click"] and u1["reached_waitlist_section"] and u1["has_waitlist_submit"]
    assert not u1["has_form_start"] and not u2["reached_waitlist_section"]
    assert u1["is_primary"] and not u3["is_primary"]


@pytest.mark.parametrize("now, visible", [(DURING, False), (AFTER, True)])
def test_daily_ga4_events_hide_signups_until_the_end(site, now, visible):
    rows = by(site(now, ga4=GA4)("SELECT * FROM marts.ga4_daily_events"), "event_name")
    assert ("waitlist_submit" in rows) == visible
    assert (rows["ab_exposure"]["events"], rows["ab_exposure"]["users"]) == (3, 3)


def test_signup_events_outside_every_window_stay_hidden(site):
    late = ga4_event(None, "u", "form_submit", at=madrid(10, month=1))
    assert site(datetime(2027, 2, 1, tzinfo=MADRID), ga4=[late])("SELECT * FROM marts.ga4_daily_events") == []


# --- deploy ---

class Client:
    def __init__(self, broken=None):
        self.sql, self.broken = [], broken

    def query(self, sql, job_config=None):
        self.sql.append(sql)
        if self.broken and self.broken in sql:
            raise RuntimeError("bad view")
        return SimpleNamespace(result=lambda: None, total_bytes_processed=1)


def test_dry_run_creates_nothing_and_needs_no_existing_view():
    client = Client()
    assert deploy(client, dry_run=True)
    assert len(client.sql) == len(VIEWS)
    for sql in client.sql:
        assert "CREATE" not in sql and "`nomad-503212.intermediate." not in sql
        sqlglot.parse_one(sql, read="bigquery")


def test_deploy_runs_in_order_and_stops_at_an_error():
    client = Client()
    assert deploy(client, dry_run=False)
    assert [re.search(r"VIEW `[^`]*\.(\w+)`", s)[1] for s in client.sql] == [n for _, n in VIEWS]
    client = Client(broken="VIEW `nomad-503212.intermediate.int_site_visitors`")
    assert not deploy(client, dry_run=False) and len(client.sql) == 3
    assert deploy_views.table_id("marts", "x") == "`nomad-503212.marts.x`"
