"""Shared types for the rule engine and its individual checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.models.finding import FindingKind
from src.models.rule import DataQualityRule, Severity


@dataclass
class RuleViolation:
    """A raw detection, prior to being turned into a persisted Finding (src/explain/generate.py).

    `severity` is optional: rule-engine violations take their severity from the
    triggering `rule`; dataset-level detections (SLA, anomaly) that have no
    single rule to inherit from may set it explicitly (e.g. a missing feed is
    more severe than a late one) — see src/explain/generate.py's precedence.
    """

    kind: FindingKind
    evidence: dict[str, Any]
    rule: DataQualityRule | None = None
    severity: Severity | None = None
