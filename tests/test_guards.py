"""Guards of the loader that need no database."""

import pytest

from pipeline import run
from pipeline.config import TABLES
from pipeline.load_supabase import LoadAborted, check_columns, check_values, describe_error

EXPOSURES = TABLES[0]
WAITLIST = TABLES[1]


def test_expected_columns_pass():
    for spec in TABLES:
        check_columns(spec, list(spec.columns))


@pytest.mark.parametrize("column", ["email", "contact_email", "e_mail", "Email"])
def test_email_column_aborts(column):
    with pytest.raises(LoadAborted) as exc:
        check_columns(WAITLIST, [*WAITLIST.columns, column])
    assert exc.value.status == "aborted_email"


@pytest.mark.parametrize("columns", [[*EXPOSURES.columns, "new"], list(EXPOSURES.columns)[1:]])
def test_changed_columns_abort(columns):
    with pytest.raises(LoadAborted) as exc:
        check_columns(EXPOSURES, columns)
    assert exc.value.status == "aborted_schema"


@pytest.mark.parametrize(
    "value", ["ana@example.com", "to ANA@EXAMPLE.CO.UK now", "/en/ana%40example.com"])
def test_email_value_aborts_without_quoting_it(value):
    with pytest.raises(LoadAborted) as exc:
        check_values(EXPOSURES, [{"utm_source": value, "id": 1}])
    assert exc.value.status == "aborted_email"
    assert "utm_source" in str(exc.value) and "xample" not in str(exc.value).lower()


@pytest.mark.parametrize("value", ["survey", "/en", "m.facebook.com", "@hipnomad", "a @ b", None])
def test_ordinary_values_pass(value):
    check_values(EXPOSURES, [{"utm_source": value}])


def test_error_details_are_hidden_in_actions(monkeypatch):
    error = ValueError("secret-host")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert "secret-host" in describe_error(error)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert "secret-host" not in describe_error(error)


def test_run_reports_a_failed_connection_without_a_traceback(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("SUPABASE_EXPORT_DB_URL", "postgresql://user:hunter2@127.0.0.1:1/db")
    assert run.main(["load", "--dry-run"]) == 1
    out = "".join(capsys.readouterr())
    assert "OperationalError" in out
    assert "127.0.0.1" not in out and "hunter2" not in out
