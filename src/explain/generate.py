"""Explain layer: converts a raw RuleViolation into a persisted Finding.

Finding's own pydantic validators (src/models/finding.py) enforce the
non-empty root_cause_explanation/recommended_fix guarantee (SC-004); this
layer is what supplies those values via the template library.
"""

from __future__ import annotations

import uuid
from typing import Any

from src.explain.templates import explain
from src.models.finding import ExplanationSource, Finding, FindingKind
from src.models.rule import DataQualityRule, Severity
from src.rules.types import RuleViolation

_DEFAULT_SEVERITY_BY_KIND: dict[FindingKind, Severity] = {
    FindingKind.PARSE_FAILURE: Severity.CRITICAL,
    FindingKind.REFERENCE_SET_STALE: Severity.WARNING,
    FindingKind.INSUFFICIENT_BASELINE: Severity.INFO,
}


def _summarize(kind: FindingKind, evidence: dict[str, Any], rule: DataQualityRule | None) -> str:
    if kind == FindingKind.RULE_VIOLATION and rule is not None:
        affected = evidence.get("affected_record_count")
        field = evidence.get("field") or ", ".join(evidence.get("key_fields", []))
        if affected is not None:
            return f"{affected} record(s) violate rule '{rule.id}' on field '{field}'"
        return f"Rule '{rule.id}' violated"
    if kind == FindingKind.REFERENCE_SET_STALE:
        return f"Reference set '{evidence.get('reference_set')}' is stale"
    if kind == FindingKind.PARSE_FAILURE:
        return f"Batch failed to parse: {evidence.get('reason')}"
    return f"{kind.value} detected"


def to_finding(
    violation: RuleViolation,
    pipeline_run_id: uuid.UUID,
    data_source_id: str,
) -> Finding:
    root_cause_explanation, recommended_fix = explain(violation.kind, violation.evidence, violation.rule)
    severity = (
        violation.severity
        or (violation.rule.severity if violation.rule is not None else None)
        or _DEFAULT_SEVERITY_BY_KIND.get(violation.kind, Severity.WARNING)
    )
    return Finding(
        pipeline_run_id=pipeline_run_id,
        data_source_id=data_source_id,
        kind=violation.kind,
        rule_id=violation.rule.id if violation.rule is not None else None,
        severity=severity,
        summary=_summarize(violation.kind, violation.evidence, violation.rule),
        root_cause_explanation=root_cause_explanation,
        recommended_fix=recommended_fix,
        evidence=violation.evidence,
        explanation_source=ExplanationSource.TEMPLATE,
    )
