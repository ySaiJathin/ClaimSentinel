"""Finding model: an instance of a rule violation or detected anomaly.

Shape matches contracts/finding-schema.md — every Finding is guaranteed to carry
a non-empty root_cause_explanation and recommended_fix (SC-004), and always
carries data_source_id/kind/severity for dashboard filtering (FR-012).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator

from src.models.rule import Severity


class FindingKind(StrEnum):
    RULE_VIOLATION = "rule_violation"
    VOLUME_ANOMALY = "volume_anomaly"
    SCHEMA_DRIFT = "schema_drift"
    SLA_RISK = "sla_risk"
    PARSE_FAILURE = "parse_failure"
    INSUFFICIENT_BASELINE = "insufficient_baseline"
    REFERENCE_SET_STALE = "reference_set_stale"


class ExplanationSource(StrEnum):
    TEMPLATE = "template"
    TEMPLATE_LLM = "template+llm"


class Finding(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    pipeline_run_id: uuid.UUID
    data_source_id: str
    kind: FindingKind
    rule_id: str | None = None
    severity: Severity
    summary: str
    root_cause_explanation: str
    recommended_fix: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    explanation_source: ExplanationSource = ExplanationSource.TEMPLATE
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("root_cause_explanation", "recommended_fix")
    @classmethod
    def must_be_non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError(
                "root_cause_explanation and recommended_fix must be non-empty (SC-004)"
            )
        return v
