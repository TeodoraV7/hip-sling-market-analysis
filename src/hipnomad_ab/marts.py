"""Rules every analysis notebook shares: when it may use real data, and where it may write."""

from datetime import datetime, timezone

from google.cloud import bigquery

PROJECT_ID = "nomad-503212"
LOCATION = "EU"
DATASETS = {"synthetic": "marts_dev", "real": "marts"}  # synthetic results never reach marts

# On every results table; a column a result has no value for stays NULL
COMMON_COLUMNS = {
    "experiment_id": "STRING",
    "window_start": "TIMESTAMP",
    "window_end": "TIMESTAMP",
    "method": "STRING",
    "n": "INT64",
    "k": "INT64",
    "rate": "FLOAT64",
    "ci_low": "FLOAT64",
    "ci_high": "FLOAT64",
    "data_mode": "STRING",
    "data_snapshot_at": "TIMESTAMP",
    "generated_at": "TIMESTAMP",
}


def check_data_mode(data_mode: str, not_before: datetime, now: datetime | None = None) -> None:
    """Stop a real run before its pre-registered date."""
    if data_mode not in DATASETS:
        raise ValueError(f"DATA_MODE must be one of {sorted(DATASETS)}, not {data_mode!r}")
    if data_mode == "real" and (now or datetime.now(timezone.utc)) < not_before:
        raise RuntimeError(f"Real data may not be analysed before {not_before.isoformat()}")


def save_table(client, table: str, rows: list[dict], columns: dict[str, str], data_mode: str) -> str:
    """Rebuild one results table and return its id. `columns` are those beyond COMMON_COLUMNS."""
    dataset = f"{PROJECT_ID}.{DATASETS[data_mode]}"
    schema = COMMON_COLUMNS | columns
    if unknown := {name for row in rows for name in row} - set(schema):
        raise ValueError(f"{table}: columns without a type: {sorted(unknown)}")
    if data_mode == "synthetic":
        target = bigquery.Dataset(dataset)
        target.location = LOCATION
        client.create_dataset(target, exists_ok=True)

    generated = {"data_mode": data_mode, "generated_at": datetime.now(timezone.utc).isoformat()}
    client.load_table_from_json(
        [dict.fromkeys(schema) | row | generated for row in rows],
        f"{dataset}.{table}",
        job_config=bigquery.LoadJobConfig(
            schema=[bigquery.SchemaField(name, type_) for name, type_ in schema.items()],
            write_disposition="WRITE_TRUNCATE"),
    ).result()
    return f"{dataset}.{table}"
