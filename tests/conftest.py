"""A scratch Postgres built from the real nomad-web migrations, and a stand-in for BigQuery.

The database tests need a local server and a checkout of nomad-web, and are skipped without them:
    TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres?sslmode=disable
    NOMAD_WEB_DIR=../nomad-web
"""

import os
import uuid
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from google.api_core.exceptions import NotFound
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

EXPORTER_PASSWORD = "test-only"


@pytest.fixture
def database():
    """(admin connection, exporter URL) of a new database with all migrations applied."""
    server, nomad_web = os.environ.get("TEST_DATABASE_URL"), os.environ.get("NOMAD_WEB_DIR")
    if not server or not nomad_web:
        pytest.skip("TEST_DATABASE_URL and NOMAD_WEB_DIR are not set")
    if conninfo_to_dict(server).get("host") not in ("localhost", "127.0.0.1"):
        pytest.fail("TEST_DATABASE_URL must be a local server: the tests create roles and databases")

    name = f"pipeline_test_{uuid.uuid4().hex[:12]}"
    identifier = sql.Identifier(name)
    with psycopg.connect(server, autocommit=True) as admin:
        for role in ("anon", "authenticated", "service_role"):
            if not admin.execute("select 1 from pg_roles where rolname = %s", [role]).fetchone():
                admin.execute(sql.SQL("create role {}").format(sql.Identifier(role)))
        admin.execute(sql.SQL("create database {}").format(identifier))
        try:
            with psycopg.connect(make_conninfo(server, dbname=name), autocommit=True) as db:
                for path in sorted(Path(nomad_web, "supabase/migrations").glob("*.sql")):
                    db.execute(path.read_text())
                db.execute(sql.SQL("alter role analytics_exporter password {}").format(EXPORTER_PASSWORD))
                yield db, make_conninfo(
                    server, dbname=name, user="analytics_exporter", password=EXPORTER_PASSWORD)
        finally:
            admin.execute(sql.SQL("drop database {} with (force)").format(identifier))


class FakeBigQuery:
    """Records load jobs and serves them back. `short` lists tables that report one row fewer than
    they were sent. `ga4_tables` and `answers` ({text in the SQL: rows}) stand in for GA4 and views.
    """

    def __init__(self, short=(), ga4_tables=None, answers=None):
        self.loads = {}
        self.short = short
        self.ga4_tables = ga4_tables
        self.answers = answers or {}

    def load_table_from_json(self, rows, table_id, job_config):
        table = table_id.split(".")[-1]
        self.loads[table] = SimpleNamespace(rows=rows, table_id=table_id, config=job_config)
        return SimpleNamespace(result=lambda: None, output_rows=len(rows) - (table in self.short))

    def get_table(self, table_id):
        table = table_id.split(".")[-1]
        if table not in self.loads:
            raise NotFound(table_id)
        # BigQuery accepts INT64 and BOOL but reports the legacy names
        legacy = {"INT64": "INTEGER", "BOOL": "BOOLEAN", "FLOAT64": "FLOAT"}
        return SimpleNamespace(name=table, schema=[
            SimpleNamespace(name=f.name, field_type=legacy.get(f.field_type, f.field_type))
            for f in self.loads[table].config.schema])

    def list_rows(self, table):
        times = {f.name for f in table.schema if f.field_type == "TIMESTAMP"}
        for row in self.loads[table.name].rows:
            yield {k: datetime.fromisoformat(v) if k in times and v else v for k, v in row.items()}

    def list_tables(self, dataset):
        if self.ga4_tables is None:
            raise NotFound(dataset)
        return [SimpleNamespace(table_id=name) for name in self.ga4_tables]

    def query(self, sql, job_config):
        for text, rows in self.answers.items():
            if text in sql:
                return SimpleNamespace(result=lambda: rows)
        raise NotFound("view")


@pytest.fixture
def fake_bigquery():
    return FakeBigQuery
