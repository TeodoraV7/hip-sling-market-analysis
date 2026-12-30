"""The access script names its tables itself; they must stay the ones the pipeline writes."""

import re

from pipeline.config import (
    CHECKS_TABLE, GA4_DATASET, LOAD_LOG_TABLE, MARTS, PROJECT_ID, REPO_ROOT, STAGING, TABLES,
)

SCRIPT = (REPO_ROOT / "scripts" / "setup_gcp.sh").read_text()


def test_the_job_gets_exactly_the_tables_it_writes():
    granted = re.search(r"^TABLES=\((.*?)^\)", SCRIPT, re.M | re.S).group(1).split()
    assert sorted(granted) == sorted(
        [f"{STAGING}.{spec.table}" for spec in TABLES]
        + [f"{STAGING}.{LOAD_LOG_TABLE}", f"{MARTS}.{CHECKS_TABLE}"])


def test_project_and_ga4_dataset_match_the_config():
    assert f"\nPROJECT={PROJECT_ID}\n" in SCRIPT and f"\nGA4_DATASET={GA4_DATASET}\n" in SCRIPT


def test_no_read_access_to_staging_as_a_whole():
    """staging.stg_survey_responses holds email addresses."""
    viewer = re.search(r"for dataset in ([^;]*); do\n[^\n]*dataViewer", SCRIPT).group(1)
    assert "staging" not in viewer
    assert "roles/bigquery.dataEditor\\` ON SCHEMA" not in SCRIPT
