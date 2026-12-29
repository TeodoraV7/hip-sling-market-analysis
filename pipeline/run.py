"""Command line entry point.

    python -m pipeline.run load              load Supabase into BigQuery staging
    python -m pipeline.run checks            check the loaded data, add the results to marts
    python -m pipeline.run load checks       both, as the daily job does
    python -m pipeline.run load --dry-run    write nothing (load --dry-run needs no Google login)

Exits with 1 when any table or any critical check fails.
"""

import argparse
import os
import sys

from dotenv import load_dotenv
from google.cloud import bigquery

from pipeline.checks import run_checks
from pipeline.config import PROJECT_ID, REPO_ROOT
from pipeline.load_supabase import describe_error, run_load


def step_load(dry_run: bool) -> bool:
    url = os.environ.get("SUPABASE_EXPORT_DB_URL")
    if not url:
        print("SUPABASE_EXPORT_DB_URL is not set (see .env.example)")
        return False
    return run_load(url, None if dry_run else bigquery.Client(project=PROJECT_ID))


def step_checks(dry_run: bool) -> bool:
    return run_checks(bigquery.Client(project=PROJECT_ID), dry_run)


STEPS = {"load": step_load, "checks": step_checks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline.run")
    parser.add_argument("steps", nargs="+", choices=STEPS, help="steps to run, in order")
    parser.add_argument("--dry-run", action="store_true", help="write nothing to BigQuery")
    args = parser.parse_args(argv)

    load_dotenv(REPO_ROOT / ".env")
    ok = True
    for name in args.steps:
        try:
            ok = STEPS[name](args.dry_run) and ok
        except Exception as exc:  # no traceback: it could quote connection details or values
            print(f"{name}: failed - {describe_error(exc)}")
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
