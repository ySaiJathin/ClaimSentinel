"""Repository layer: save/query PipelineRun, Finding, and BaselineProfile records."""

from __future__ import annotations

import statistics

from sqlalchemy import Engine, delete, insert, select, update

from src.models.baseline_profile import BaselineProfile
from src.models.data_source import SchemaField
from src.models.finding import Finding
from src.models.pipeline_run import PipelineRun
from src.persistence.db import baseline_profiles, findings, pipeline_runs


def _run_to_row(run: PipelineRun) -> dict:
    return {
        "id": str(run.id),
        "data_source_id": run.data_source_id,
        "started_at": run.started_at.isoformat(),
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "batch_path": run.batch_path,
        "record_count": run.record_count,
        "status": run.status.value,
        "sla_status": run.sla_status.value,
    }


def _row_to_run(row) -> PipelineRun:
    return PipelineRun.model_validate(
        {
            "id": row.id,
            "data_source_id": row.data_source_id,
            "started_at": row.started_at,
            "completed_at": row.completed_at,
            "batch_path": row.batch_path,
            "record_count": row.record_count,
            "status": row.status,
            "sla_status": row.sla_status,
        }
    )


def save_pipeline_run(engine: Engine, run: PipelineRun) -> None:
    row = _run_to_row(run)
    with engine.begin() as conn:
        exists = conn.execute(
            select(pipeline_runs.c.id).where(pipeline_runs.c.id == row["id"])
        ).first()
        if exists:
            conn.execute(
                update(pipeline_runs).where(pipeline_runs.c.id == row["id"]).values(**row)
            )
        else:
            conn.execute(insert(pipeline_runs).values(**row))


def list_pipeline_runs(engine: Engine, data_source_id: str | None = None) -> list[PipelineRun]:
    stmt = select(pipeline_runs).order_by(pipeline_runs.c.started_at.desc())
    if data_source_id:
        stmt = stmt.where(pipeline_runs.c.data_source_id == data_source_id)
    with engine.connect() as conn:
        rows = conn.execute(stmt).all()
    return [_row_to_run(r) for r in rows]


def _finding_to_row(finding: Finding) -> dict:
    return {
        "id": str(finding.id),
        "pipeline_run_id": str(finding.pipeline_run_id),
        "data_source_id": finding.data_source_id,
        "kind": finding.kind.value,
        "rule_id": finding.rule_id,
        "severity": finding.severity.value,
        "summary": finding.summary,
        "root_cause_explanation": finding.root_cause_explanation,
        "recommended_fix": finding.recommended_fix,
        "evidence": finding.evidence,
        "explanation_source": finding.explanation_source.value,
        "created_at": finding.created_at.isoformat(),
    }


def _row_to_finding(row) -> Finding:
    return Finding.model_validate(
        {
            "id": row.id,
            "pipeline_run_id": row.pipeline_run_id,
            "data_source_id": row.data_source_id,
            "kind": row.kind,
            "rule_id": row.rule_id,
            "severity": row.severity,
            "summary": row.summary,
            "root_cause_explanation": row.root_cause_explanation,
            "recommended_fix": row.recommended_fix,
            "evidence": row.evidence,
            "explanation_source": row.explanation_source,
            "created_at": row.created_at,
        }
    )


def save_findings(engine: Engine, findings_list: list[Finding]) -> None:
    if not findings_list:
        return
    rows = [_finding_to_row(f) for f in findings_list]
    with engine.begin() as conn:
        conn.execute(insert(findings), rows)


def list_findings(
    engine: Engine,
    data_source_id: str | None = None,
    kind: str | None = None,
    severity: str | None = None,
    pipeline_run_id: str | None = None,
) -> list[Finding]:
    stmt = select(findings).order_by(findings.c.created_at.desc())
    if data_source_id:
        stmt = stmt.where(findings.c.data_source_id == data_source_id)
    if kind:
        stmt = stmt.where(findings.c.kind == kind)
    if severity:
        stmt = stmt.where(findings.c.severity == severity)
    if pipeline_run_id:
        stmt = stmt.where(findings.c.pipeline_run_id == pipeline_run_id)
    with engine.connect() as conn:
        rows = conn.execute(stmt).all()
    return [_row_to_finding(r) for r in rows]


def _profile_to_row(profile: BaselineProfile) -> dict:
    return {
        "data_source_id": profile.data_source_id,
        "volume_rolling_mean": profile.volume_rolling_mean,
        "volume_rolling_stddev": profile.volume_rolling_stddev,
        "last_known_schema": [f.model_dump(mode="json") for f in profile.last_known_schema],
        "run_count": profile.run_count,
    }


def _row_to_profile(row) -> BaselineProfile:
    return BaselineProfile.model_validate(
        {
            "data_source_id": row.data_source_id,
            "volume_rolling_mean": row.volume_rolling_mean,
            "volume_rolling_stddev": row.volume_rolling_stddev,
            "last_known_schema": [SchemaField.model_validate(f) for f in row.last_known_schema],
            "run_count": row.run_count,
        }
    )


def get_baseline_profile(engine: Engine, data_source_id: str) -> BaselineProfile | None:
    stmt = select(baseline_profiles).where(baseline_profiles.c.data_source_id == data_source_id)
    with engine.connect() as conn:
        row = conn.execute(stmt).first()
    return _row_to_profile(row) if row else None


def upsert_baseline_profile(engine: Engine, profile: BaselineProfile) -> None:
    row = _profile_to_row(profile)
    with engine.begin() as conn:
        exists = conn.execute(
            select(baseline_profiles.c.data_source_id).where(
                baseline_profiles.c.data_source_id == row["data_source_id"]
            )
        ).first()
        if exists:
            conn.execute(
                update(baseline_profiles)
                .where(baseline_profiles.c.data_source_id == row["data_source_id"])
                .values(**row)
            )
        else:
            conn.execute(insert(baseline_profiles).values(**row))


def reset_baseline_profile(engine: Engine, data_source_id: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            delete(baseline_profiles).where(baseline_profiles.c.data_source_id == data_source_id)
        )


def get_recent_volume_history(
    engine: Engine, data_source_id: str, limit: int
) -> list[int]:
    """Record counts of the most recent successfully-parsed runs, oldest first."""
    stmt = (
        select(pipeline_runs.c.record_count)
        .where(pipeline_runs.c.data_source_id == data_source_id)
        .where(pipeline_runs.c.status != "failed_to_parse")
        .order_by(pipeline_runs.c.started_at.desc())
        .limit(limit)
    )
    with engine.connect() as conn:
        rows = conn.execute(stmt).all()
    return [r.record_count for r in reversed(rows)]


def update_baseline_after_run(
    engine: Engine,
    data_source_id: str,
    observed_columns: list[str],
    expected_schema: list[SchemaField],
    baseline_window_runs: int,
) -> BaselineProfile:
    """Fold the just-saved run into the rolling baseline (FR-015).

    Must be called AFTER `save_pipeline_run` for the current run so its volume
    counts toward the rolling window. `last_known_schema` is set to the columns
    actually observed in this batch (not the static config), so schema-drift
    detection is "did the structure change since the last run", not "does it
    still match the original config" — a structure that changes and then stays
    changed is flagged once, not on every subsequent run.
    """
    history = get_recent_volume_history(engine, data_source_id, baseline_window_runs)
    mean = statistics.fmean(history) if history else 0.0
    stddev = statistics.pstdev(history) if len(history) > 1 else 0.0

    type_by_name = {f.field_name: f.type for f in expected_schema}
    last_known_schema = [
        SchemaField(field_name=name, type=type_by_name.get(name, "string"), required=False)
        for name in observed_columns
    ]

    profile = BaselineProfile(
        data_source_id=data_source_id,
        volume_rolling_mean=mean,
        volume_rolling_stddev=stddev,
        last_known_schema=last_known_schema,
        run_count=len(history),
    )
    upsert_baseline_profile(engine, profile)
    return profile
