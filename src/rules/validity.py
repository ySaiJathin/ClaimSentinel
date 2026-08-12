"""Validity check: flags values outside an expected pattern, allowed-value list, or
numeric range.

Supports three condition shapes (see contracts/rule-config-schema.md):
  condition: {pattern: "<regex>"}
  condition: {allowed_values: [...]}
  condition: {min: <number>} and/or {max: <number>}
"""

from __future__ import annotations

import re

import pandas as pd

from src.models.finding import FindingKind
from src.models.rule import DataQualityRule
from src.rules.types import RuleViolation

MAX_SAMPLE_VALUES = 5


def check(df: pd.DataFrame, rule: DataQualityRule) -> RuleViolation | None:
    field = rule.target_field
    if field is None or field not in df.columns:
        return None

    values = df[field].astype(str)
    non_empty_mask = values.str.strip() != ""

    if "pattern" in rule.condition:
        pattern = re.compile(rule.condition["pattern"])
        valid_mask = values.apply(lambda v: bool(pattern.match(v)))
    elif "allowed_values" in rule.condition:
        allowed = set(rule.condition["allowed_values"])
        valid_mask = values.isin(allowed)
    elif "min" in rule.condition or "max" in rule.condition:
        numeric = pd.to_numeric(values, errors="coerce")
        valid_mask = numeric.notna()
        if "min" in rule.condition:
            valid_mask &= numeric >= rule.condition["min"]
        if "max" in rule.condition:
            valid_mask &= numeric <= rule.condition["max"]
    else:
        return None

    invalid_mask = non_empty_mask & ~valid_mask
    affected_count = int(invalid_mask.sum())
    if affected_count == 0:
        return None

    sample_values = values[invalid_mask].unique()[:MAX_SAMPLE_VALUES].tolist()
    return RuleViolation(
        kind=FindingKind.RULE_VIOLATION,
        rule=rule,
        evidence={
            "field": field,
            "affected_record_count": affected_count,
            "total_record_count": len(df),
            "sample_offending_values": sample_values,
        },
    )
