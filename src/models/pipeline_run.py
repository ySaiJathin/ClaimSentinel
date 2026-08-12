"""PipelineRun model: one ingestion/evaluation event for a DataSource."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class RunStatus(StrEnum):
    OK = "ok"
    WARNINGS = "warnings"
    CRITICAL = "critical"
    FAILED_TO_PARSE = "failed_to_parse"


class SlaStatus(StrEnum):
    ON_TIME = "on_time"
    LATE = "late"
    MISSING = "missing"


class PipelineRun(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    data_source_id: str
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None
    batch_path: str
    record_count: int = 0
    status: RunStatus = RunStatus.OK
    sla_status: SlaStatus = SlaStatus.ON_TIME
