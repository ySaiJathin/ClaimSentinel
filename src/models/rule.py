"""DataQualityRule model: a configurable check definition loaded from a DataSource's rule config."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class RuleType(StrEnum):
    COMPLETENESS = "completeness"
    VALIDITY = "validity"
    UNIQUENESS = "uniqueness"
    REFERENTIAL_INTEGRITY = "referential_integrity"
    TIMELINESS = "timeliness"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class DataQualityRule(BaseModel):
    id: str
    type: RuleType
    target_field: str | None = None
    condition: dict[str, Any] = Field(default_factory=dict)
    severity: Severity
    enabled: bool = True
