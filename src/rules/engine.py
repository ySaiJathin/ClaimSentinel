"""Rule engine orchestrator: runs all enabled DataQualityRules for a batch."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.models.data_source import DataSource
from src.models.rule import DataQualityRule, RuleType
from src.rules import completeness, referential_integrity, uniqueness, validity
from src.rules.types import RuleViolation

_CHECKS = {
    RuleType.COMPLETENESS: lambda df, rule, reference_dir: completeness.check(df, rule),
    RuleType.VALIDITY: lambda df, rule, reference_dir: validity.check(df, rule),
    RuleType.UNIQUENESS: lambda df, rule, reference_dir: uniqueness.check(df, rule),
    RuleType.REFERENTIAL_INTEGRITY: lambda df, rule, reference_dir: referential_integrity.check(
        df, rule, reference_dir
    ),
}


def run_rules(
    df: pd.DataFrame,
    data_source: DataSource,
    rules: list[DataQualityRule],
    reference_dir: Path,
) -> list[RuleViolation]:
    """Run every enabled row/dataset-level rule (timeliness is handled separately
    by the orchestrator, since it isn't a per-row check — see User Story 2).
    """
    violations: list[RuleViolation] = []
    for rule in rules:
        if not rule.enabled:
            continue
        check_fn = _CHECKS.get(rule.type)
        if check_fn is None:
            continue
        result = check_fn(df, rule, reference_dir)
        if result is not None:
            violations.append(result)
    return violations
