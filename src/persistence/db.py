"""SQLite schema and SQLAlchemy engine setup for pipeline_runs, findings, and baseline_profiles."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import (
    JSON,
    Column,
    Engine,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
)

DEFAULT_DB_PATH = "monitor.db"

metadata = MetaData()

pipeline_runs = Table(
    "pipeline_runs",
    metadata,
    Column("id", String, primary_key=True),
    Column("data_source_id", String, nullable=False, index=True),
    Column("started_at", String, nullable=False),
    Column("completed_at", String, nullable=True),
    Column("batch_path", String, nullable=False),
    Column("record_count", Integer, nullable=False, default=0),
    Column("status", String, nullable=False),
    Column("sla_status", String, nullable=False),
)

findings = Table(
    "findings",
    metadata,
    Column("id", String, primary_key=True),
    Column("pipeline_run_id", String, nullable=False, index=True),
    Column("data_source_id", String, nullable=False, index=True),
    Column("kind", String, nullable=False, index=True),
    Column("rule_id", String, nullable=True),
    Column("severity", String, nullable=False, index=True),
    Column("summary", String, nullable=False),
    Column("root_cause_explanation", String, nullable=False),
    Column("recommended_fix", String, nullable=False),
    Column("evidence", JSON, nullable=False, default=dict),
    Column("explanation_source", String, nullable=False),
    Column("created_at", String, nullable=False),
)

baseline_profiles = Table(
    "baseline_profiles",
    metadata,
    Column("data_source_id", String, primary_key=True),
    Column("volume_rolling_mean", Float, nullable=False, default=0.0),
    Column("volume_rolling_stddev", Float, nullable=False, default=0.0),
    Column("last_known_schema", JSON, nullable=False, default=list),
    Column("run_count", Integer, nullable=False, default=0),
)


def get_engine(db_path: str | Path = DEFAULT_DB_PATH) -> Engine:
    return create_engine(f"sqlite:///{db_path}")


def init_db(engine: Engine) -> None:
    metadata.create_all(engine)
