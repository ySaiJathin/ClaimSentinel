"""Timeliness/SLA check: compares batch ingestion time against a DataSource's sla_schedule.

Per research.md §7, since the reference datasets are static downloads rather than a
live pipeline, the prototype treats each `monitor run` invocation's wall-clock time
as the "arrival" for SLA purposes, evaluated against the configured expected_by
time-of-day (local time) — a documented, testable simplification, not a hidden one.
"""

from __future__ import annotations

from datetime import datetime
from datetime import time as dt_time

from src.models.data_source import DataSource
from src.models.finding import FindingKind
from src.models.pipeline_run import SlaStatus
from src.models.rule import Severity
from src.rules.types import RuleViolation


def evaluate_sla(
    data_source: DataSource, ingestion_time: datetime, batch_found: bool
) -> tuple[SlaStatus, RuleViolation | None]:
    expected_by = _parse_time(data_source.sla_schedule.expected_by)

    if not batch_found:
        violation = RuleViolation(
            kind=FindingKind.SLA_RISK,
            severity=Severity.CRITICAL,
            evidence={
                "data_source_id": data_source.id,
                "expected_by": data_source.sla_schedule.expected_by,
                "frequency": data_source.sla_schedule.frequency,
                "status": "missing",
            },
        )
        return SlaStatus.MISSING, violation

    if ingestion_time.time() <= expected_by:
        return SlaStatus.ON_TIME, None

    expected_dt = datetime.combine(ingestion_time.date(), expected_by)
    delay_minutes = int((ingestion_time - expected_dt).total_seconds() // 60)
    violation = RuleViolation(
        kind=FindingKind.SLA_RISK,
        severity=Severity.WARNING,
        evidence={
            "data_source_id": data_source.id,
            "expected_by": data_source.sla_schedule.expected_by,
            "actual_time": ingestion_time.time().isoformat(timespec="minutes"),
            "elapsed_delay_minutes": delay_minutes,
            "status": "late",
        },
    )
    return SlaStatus.LATE, violation


def _parse_time(value: str) -> dt_time:
    hour_str, minute_str = value.split(":")
    return dt_time(int(hour_str), int(minute_str))
