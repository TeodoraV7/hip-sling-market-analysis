"""Load the Supabase `analytics` views into BigQuery `staging`.

Every run replaces each staging table with a full snapshot (WRITE_TRUNCATE), so it can be repeated
at any time, and a signup deleted in Supabase also leaves staging. All views are read in one
transaction, so the tables describe the same moment.

A table that fails its guards keeps its previous snapshot; the other tables are still loaded.
Nothing here prints rows, visitor IDs or UTM values: GitHub Actions logs are public.
"""

import os
import re
from datetime import date, datetime, timezone
from uuid import UUID

import psycopg
from google.cloud import bigquery
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from pipeline.config import (
    LOAD_LOG_COLUMNS, LOAD_LOG_TABLE, LOADED_AT, PROJECT_ID, STAGING, TABLES, TableSpec, git_sha,
)

SOURCE_SCHEMA = "analytics"
# %40 is an encoded @, which a landing path can contain
EMAIL_VALUE = re.compile(r"[^\s@/?&=]+(?:@|%40)[^\s@/?&=]+\.[a-z]{2,}", re.IGNORECASE)
EMAIL_COLUMN = re.compile(r"e_?mail", re.IGNORECASE)
EMAIL_COLUMN_ALLOWED = {"is_duplicate_email"}  # a boolean flag


class LoadAborted(Exception):
    """A guard stopped the load of one table. The message is safe to print."""

    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


def describe_error(exc: Exception) -> str:
    """Database errors can quote row values or the host: show only their type in public logs."""
    if isinstance(exc, LoadAborted) or not os.environ.get("GITHUB_ACTIONS"):
        return f"{type(exc).__name__}: {exc}"
    return f"{type(exc).__name__} (details hidden: public log; run locally to see them)"


def connect(url: str) -> psycopg.Connection:
    params = conninfo_to_dict(url)
    params.setdefault("sslmode", "require")
    params.setdefault("connect_timeout", 15)
    conn = psycopg.connect(**params)
    conn.read_only = True
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    return conn


def check_email_columns(spec: TableSpec, actual: list[str]) -> None:
    emails = [c for c in actual if EMAIL_COLUMN.search(c) and c not in EMAIL_COLUMN_ALLOWED]
    if emails:
        raise LoadAborted("aborted_email", f"email-like column in {spec.source_view}: {emails}")


def check_columns(spec: TableSpec, actual: list[str]) -> None:
    check_email_columns(spec, actual)
    missing = sorted(set(spec.columns) - set(actual))
    unexpected = sorted(set(actual) - set(spec.columns))
    if missing or unexpected:
        raise LoadAborted(
            "aborted_schema",
            f"{spec.source_view} does not match config.py: missing {missing}, unexpected {unexpected}",
        )


def check_values(spec: TableSpec, rows: list[dict]) -> None:
    found = sorted({
        column for row in rows for column, value in row.items()
        if isinstance(value, str) and EMAIL_VALUE.search(value)
    })
    if found:
        raise LoadAborted("aborted_email", f"email-like value in {spec.source_view}, columns {found}")


def to_json_value(value):
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def read_view(conn: psycopg.Connection, spec: TableSpec) -> tuple[int, list[dict]]:
    """Source row count and rows. The columns are checked before any row is read."""
    view = sql.Identifier(SOURCE_SCHEMA, spec.source_view)
    with conn.cursor() as cur:
        cur.execute(sql.SQL("select * from {} limit 0").format(view))
        check_columns(spec, [c.name for c in cur.description])

        cur.execute(sql.SQL("select count(*) from {}").format(view))
        source_rows = cur.fetchone()[0]

        names = list(spec.columns)
        cur.execute(sql.SQL("select {} from {}").format(
            sql.SQL(", ").join(map(sql.Identifier, names)), view))
        rows = [dict(zip(names, map(to_json_value, row))) for row in cur]

    if not rows and not spec.allow_empty:
        raise LoadAborted("aborted_empty", f"{spec.source_view} returned no rows; check its grants")
    check_values(spec, rows)
    return source_rows, rows


def bq_schema(columns: dict[str, str]) -> list[bigquery.SchemaField]:
    return [bigquery.SchemaField(name, type_) for name, type_ in columns.items()]


def load_rows(
    client, table: str, columns: dict[str, str], rows: list[dict], disposition: str,
    dataset: str = STAGING,
) -> int:
    job = client.load_table_from_json(
        rows,
        f"{PROJECT_ID}.{dataset}.{table}",
        job_config=bigquery.LoadJobConfig(
            schema=bq_schema(columns), autodetect=False, write_disposition=disposition),
    )
    job.result()
    return job.output_rows


def run_load(url: str, client) -> bool:
    """Load every table and append the run to the load log. client=None reads and checks only.

    Returns True when every table succeeded.
    """
    run_at = datetime.now(timezone.utc).isoformat()
    sha = git_sha()
    log = {
        spec.table: {"run_at": run_at, "table": spec.table, "source_rows": None,
                     "loaded_rows": None, "git_sha": sha, "status": "failed"}
        for spec in TABLES
    }

    def fail(spec: TableSpec, exc: Exception) -> None:
        log[spec.table]["status"] = getattr(exc, "status", "failed")
        print(f"{spec.table}: {log[spec.table]['status']} - {describe_error(exc)}")

    # Read everything first: one transaction gives one snapshot, and is not held during the loads
    snapshots = {}
    with connect(url) as conn, conn.transaction():
        for spec in TABLES:
            try:
                with conn.transaction():  # savepoint: a failed query must not stop the others
                    log[spec.table]["source_rows"], snapshots[spec.table] = read_view(conn, spec)
            except Exception as exc:
                fail(spec, exc)

    for spec in TABLES:
        if spec.table not in snapshots:
            continue
        entry = log[spec.table]
        try:
            if client is None:
                entry["status"] = "dry_run"
            else:
                entry["loaded_rows"] = load_rows(
                    client, spec.table, spec.columns | {LOADED_AT: "TIMESTAMP"},
                    [row | {LOADED_AT: run_at} for row in snapshots[spec.table]], "WRITE_TRUNCATE")
                if entry["loaded_rows"] != entry["source_rows"]:
                    raise LoadAborted("row_mismatch", "loaded rows differ from the source")
                entry["status"] = "ok"
        except Exception as exc:
            fail(spec, exc)
        else:
            count = f", {entry['source_rows']} rows" if spec.print_count else ""
            print(f"{spec.table}: {entry['status']}{count}")

    if client is not None:
        load_rows(client, LOAD_LOG_TABLE, LOAD_LOG_COLUMNS, list(log.values()), "WRITE_APPEND")
    return all(entry["status"] in ("ok", "dry_run") for entry in log.values())
