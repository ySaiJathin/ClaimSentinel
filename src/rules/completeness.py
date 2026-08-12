"""Completeness check: flags missing/blank values in a required field."""

from __future__ import annotations

import pandas as pd

from src.models.finding import FindingKind
from src.models.rule import DataQualityRule
from src.rules.types import RuleViolation

MAX_SAMPLE_INDICES = 5


def check(df: pd.DataFrame, rule: DataQualityRule) -> RuleViolation | None:
    field = rule.target_field
    if field is None or field not in df.columns:
        return None

    missing_mask = df[field].astype(str).str.strip() == ""
    affected_count = int(missing_mask.sum())
    if affected_count == 0:
        return None

    sample_indices = df.index[missing_mask][:MAX_SAMPLE_INDICES].tolist()
    return RuleViolation(
        kind=FindingKind.RULE_VIOLATION,
        rule=rule,
        evidence={
            "field": field,
            "affected_record_count": affected_count,
            "total_record_count": len(df),
            "sample_row_indices": sample_indices,
        },
    )
