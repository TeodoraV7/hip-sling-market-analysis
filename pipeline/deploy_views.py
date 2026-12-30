"""Create the website views in BigQuery from their SQL files.

    python -m pipeline.deploy_views --dry-run    check the SQL, show the bytes it reads, change nothing
    python -m pipeline.deploy_views              create or replace the views

Run by hand after a merge that changes sql/, with your own Google login. The survey and benchmark
views are not touched.
"""

import argparse
import sys

from google.cloud import bigquery

from pipeline.config import INTERMEDIATE, MARTS, PROJECT_ID, REPO_ROOT

# A view comes after the views it reads
VIEWS = (
    (INTERMEDIATE, "int_site_experiments"),
    (INTERMEDIATE, "int_site_signups"),
    (INTERMEDIATE, "int_site_visitors"),
    (INTERMEDIATE, "int_site_consent"),
    (INTERMEDIATE, "int_ga4_events"),
    (INTERMEDIATE, "int_ga4_users"),
    (MARTS, "site_daily_traffic"),
    (MARTS, "site_daily_consent"),
    (MARTS, "site_sample_ratio"),
    (MARTS, "ga4_daily_events"),
)


def table_id(dataset: str, name: str) -> str:
    return f"`{PROJECT_ID}.{dataset}.{name}`"


def read_sql(dataset: str, name: str) -> str:
    return (REPO_ROOT / "sql" / dataset / f"{name}.sql").read_text()


def view_queries() -> dict[str, str]:
    """The query of each view, with the views it reads written out inside it.

    A dry run needs this: it creates nothing, so a view cannot yet read a new one before it.
    """
    queries = {}
    for dataset, name in VIEWS:
        header = f"CREATE OR REPLACE VIEW {table_id(dataset, name)} AS\n"
        _, found, query = read_sql(dataset, name).partition(header)
        if not found:
            raise ValueError(f"{name}.sql does not create {table_id(dataset, name)}")
        query = query.strip().removesuffix(";")
        for upstream, upstream_query in queries.items():
            query = query.replace(upstream, f"(\n{upstream_query}\n)")
        queries[table_id(dataset, name)] = query
    return queries


def deploy(client, dry_run: bool) -> bool:
    """Returns True when every view passed. Stops at the first error unless it is a dry run."""
    ok = True
    queries = view_queries()
    for dataset, name in VIEWS:
        try:
            if dry_run:
                job = client.query(
                    queries[table_id(dataset, name)],
                    job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False))
                print(f"{dataset}.{name}: valid, reads {job.total_bytes_processed / 1e6:.2f} MB")
            else:
                client.query(read_sql(dataset, name)).result()
                print(f"{dataset}.{name}: created")
        except Exception as exc:
            print(f"{dataset}.{name}: failed - {exc}")
            ok = False
            if not dry_run:
                break
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline.deploy_views")
    parser.add_argument("--dry-run", action="store_true", help="check only, create nothing")
    args = parser.parse_args(argv)
    return 0 if deploy(bigquery.Client(project=PROJECT_ID), args.dry_run) else 1


if __name__ == "__main__":
    sys.exit(main())
