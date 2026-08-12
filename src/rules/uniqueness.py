"""Uniqueness check: flags duplicate records within a batch by a set of key fields."""

from __future__ import annotations

import pandas as pd

from src.models.finding import FindingKind
from src.models.rule import DataQualityRule
from src.rules.types import RuleViolation

MAX_SAMPLE_KEYS = 5


def check(df: pd.DataFrame, rule: DataQualityRule) -> RuleViolation | None:
    key_fields = [f for f in (rule.condition.get("key_fields") or []) if f in df.columns]
    if not key_fields:
        return None

    dup_mask = df.duplicated(subset=key_fields, keep=False)
    affected_count = int(dup_mask.sum())
    if affected_count == 0:
        return None

    sample_keys = (
        df.loc[dup_mask, key_fields].drop_duplicates().head(MAX_SAMPLE_KEYS).to_dict("records")
    )
    return RuleViolation(
        kind=FindingKind.RULE_VIOLATION,
        rule=rule,
        evidence={
            "key_fields": key_fields,
            "affected_record_count": affected_count,
            "total_record_count": len(df),
            "sample_duplicate_keys": sample_keys,
        },
    )
