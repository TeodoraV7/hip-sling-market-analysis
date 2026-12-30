"""Settings and table map of the website data pipeline.

The column lists are the contract with the `analytics` views of the nomad-web repo
(supabase/migrations). A view that gains, loses or renames a column makes the load of its table
fail until this file is updated on purpose.
"""

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

PROJECT_ID = "nomad-503212"
STAGING = "staging"
INTERMEDIATE = "intermediate"
MARTS = "marts"
CHECKS_TABLE = "pipeline_data_checks"
# Dataset of the GA4 daily export, analytics_<property_id>. None: the GA4 checks are skipped.
GA4_DATASET = "analytics_570326280"
LOAD_LOG_TABLE = "stg_load_log"
LOADED_AT = "_loaded_at"

REPO_ROOT = Path(__file__).resolve().parent.parent

# Variants per experiment, in the order of nomad-web src/experiments/config.ts (50/50 split)
EXPERIMENTS = {
    "soft_launch_aa_v1": ("A1", "A2"),
    "hero_message_v1": ("A", "B"),
}


@dataclass(frozen=True)
class TableSpec:
    source_view: str
    table: str
    columns: dict[str, str]  # column name -> BigQuery type, in view order
    # An empty source is more likely a lost grant than real, so it must not replace good data
    allow_empty: bool = False
    # False: the row count is not printed. Actions logs are public, and signups printed next to
    # exposures would give away the signup rate.
    print_count: bool = True


TABLES = (
    TableSpec(
        source_view="v_exposures",
        table="stg_ab_exposures",
        columns={
            "id": "INT64",
            "visitor_id": "STRING",
            "experiment_id": "STRING",
            "variant": "STRING",
            "first_seen_at": "TIMESTAMP",
            "exposed_at": "TIMESTAMP",
            "lang": "STRING",
            "landing_path": "STRING",
            "utm_source": "STRING",
            "utm_medium": "STRING",
            "utm_campaign": "STRING",
            "referrer_domain": "STRING",
            "device_type": "STRING",
            "is_internal": "BOOL",
        },
    ),
    TableSpec(
        source_view="v_waitlist",
        table="stg_waitlist_signups",
        allow_empty=True,
        print_count=False,
        columns={
            "id": "STRING",
            "country": "STRING",
            "child_age": "STRING",
            "main_use": "STRING",
            "first_accessory": "STRING",
            "language": "STRING",
            "status": "STRING",
            "confirmed_at": "TIMESTAMP",
            "unsubscribed_at": "TIMESTAMP",
            "created_at": "TIMESTAMP",
            "utm_source": "STRING",
            "utm_medium": "STRING",
            "utm_campaign": "STRING",
            "utm_content": "STRING",
            "utm_term": "STRING",
            "referrer": "STRING",
            "landing_path": "STRING",
            "hero_variant": "STRING",
            "visitor_id": "STRING",
            "experiment_id": "STRING",
            "variant": "STRING",
            "consent_analytics": "BOOL",
            "is_internal": "BOOL",
            "ga_client_id": "STRING",
            "ga_session_id": "STRING",
            "is_duplicate_email": "BOOL",
        },
    ),
    TableSpec(
        source_view="v_consent",
        table="stg_cookie_consent",
        allow_empty=True,
        columns={
            "id": "INT64",
            "decision": "STRING",
            "lang": "STRING",
            "landing_path": "STRING",
            "is_internal": "BOOL",
            "created_at": "TIMESTAMP",
        },
    ),
    TableSpec(
        source_view="v_data_quality",
        table="stg_supabase_data_quality",
        columns={
            "check_name": "STRING",
            "severity": "STRING",
            "status": "STRING",
            "observed": "STRING",
            "expected": "STRING",
            "note": "STRING",
        },
    ),
)

LOAD_LOG_COLUMNS = {
    "run_at": "TIMESTAMP",
    "table": "STRING",
    "source_rows": "INT64",
    "loaded_rows": "INT64",
    "git_sha": "STRING",
    "status": "STRING",
}

CHECKS_COLUMNS = {
    "run_at": "TIMESTAMP",
    "layer": "STRING",
    "check_name": "STRING",
    "severity": "STRING",
    "status": "STRING",
    "observed": "STRING",
    "expected": "STRING",
    "note": "STRING",
}


def git_sha() -> str:
    """Commit the run was made from: set by GitHub Actions, read from git locally."""
    if sha := os.environ.get("GITHUB_SHA"):
        return sha
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
