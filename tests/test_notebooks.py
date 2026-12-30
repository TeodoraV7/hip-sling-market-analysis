"""Runs the notebook top to bottom, and checks the rules on real data and on where results go."""

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from hipnomad_ab import marts

NOTEBOOK = Path(__file__).parent.parent / "notebooks/ab_sample_size.ipynb"


class FakeClient:
    def __init__(self):
        self.created, self.loads = [], {}

    def create_dataset(self, dataset, exists_ok):
        self.created.append((dataset.dataset_id, dataset.location))

    def load_table_from_json(self, rows, table_id, job_config):
        json.dumps(rows, allow_nan=False)  # what BigQuery would receive
        self.loads[table_id] = SimpleNamespace(rows=rows, config=job_config)
        return SimpleNamespace(result=lambda: None)


@pytest.fixture
def notebook():
    cells = json.loads(NOTEBOOK.read_text())["cells"]
    namespace = {}
    for cell in cells:
        if cell["cell_type"] == "code":
            assert not cell["outputs"], "clear the outputs before committing"
            exec("".join(cell["source"]), namespace)
    return namespace


def test_notebook_defaults_are_safe_and_match_the_plan(notebook):
    assert notebook["DATA_MODE"] == "synthetic" and notebook["SAVE_TO_BIGQUERY"] is False
    grid = notebook["grid"]
    assert len(grid) == 4 * 3 * 2 * 4
    row = grid.query("rate == 0.10 and mde_rel == 0.50 and confidence == 0.95 and visitors_per_day == 20").iloc[0]
    assert row["n_per_group"] == 686 and row["days_needed"] == 69 and not row["is_feasible"]


def test_synthetic_results_go_to_marts_dev_only(notebook):
    client = FakeClient()
    notebook["run_pipeline"](client)
    assert list(client.loads) == ["nomad-503212.marts_dev.ab_sample_size_grid"]
    assert client.created == [("marts_dev", "EU")]
    load = client.loads["nomad-503212.marts_dev.ab_sample_size_grid"]
    names = [field.name for field in load.config.schema]
    assert set(marts.COMMON_COLUMNS) <= set(names)
    assert all(list(row) == names and row["data_mode"] == "synthetic" for row in load.rows)


def test_real_mode_waits_for_its_date_and_needs_inputs(notebook, monkeypatch):
    notebook["DATA_MODE"] = "real"
    monkeypatch.setitem(notebook, "ANALYSIS_NOT_BEFORE", datetime(2999, 1, 1, tzinfo=timezone.utc))
    with pytest.raises(RuntimeError):
        notebook["build_grid"]()
    monkeypatch.setitem(notebook, "ANALYSIS_NOT_BEFORE", datetime(2000, 1, 1, tzinfo=timezone.utc))
    with pytest.raises(ValueError):
        notebook["build_grid"]()
    notebook.update(REAL_BASELINE=0.12, REAL_VISITORS_PER_DAY=35.5)
    client = FakeClient()
    notebook["run_pipeline"](client)
    assert list(client.loads) == ["nomad-503212.marts.ab_sample_size_grid"] and not client.created


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError):
        marts.check_data_mode("Real", datetime(2000, 1, 1, tzinfo=timezone.utc))
