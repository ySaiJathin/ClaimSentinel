"""Referential integrity check: flags records referencing a value absent from a ReferenceSet.

Per the Edge Case in spec.md ("what happens when a reference dataset ... is itself
stale"), a stale reference set produces a single `reference_set_stale` finding
instead of treating every lookup as a referential-integrity break.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from src.models.finding import FindingKind
from src.models.reference_set import DEFAULT_STALENESS_WINDOW_DAYS, ReferenceSet
from src.models.rule import DataQualityRule
from src.rules.types import RuleViolation

MAX_SAMPLE_VALUES = 5


def check(df: pd.DataFrame, rule: DataQualityRule, reference_dir: Path) -> RuleViolation | None:
    field = rule.target_field
    if field is None or field not in df.columns:
        return None

    reference_set_id = rule.condition.get("reference_set")
    reference_key = rule.condition.get("reference_key", field)
    if not reference_set_id:
        return None

    candidates = list(Path(reference_dir).glob(f"{reference_set_id}.*"))
    if not candidates:
        # A valid config guarantees a matching file exists (rule-config-schema.md
        # validation rule 4); if it's missing at run time, skip rather than crash.
        return None
    ref_path = candidates[0]

    refreshed_at = datetime.fromtimestamp(ref_path.stat().st_mtime, tz=UTC)
    reference_set = ReferenceSet(
        id=reference_set_id,
        source_path=str(ref_path),
        key_field=reference_key,
        refreshed_at=refreshed_at,
    )
    if reference_set.is_stale(datetime.now(UTC)):
        return RuleViolation(
            kind=FindingKind.REFERENCE_SET_STALE,
            rule=rule,
            evidence={
                "reference_set": reference_set_id,
                "refreshed_at": refreshed_at.isoformat(),
                "staleness_window_days": DEFAULT_STALENESS_WINDOW_DAYS,
            },
        )

    ref_df = pd.read_csv(ref_path, dtype=str, keep_default_na=False)
    if reference_key not in ref_df.columns:
        return None
    valid_keys = set(ref_df[reference_key])

    values = df[field].astype(str)
    non_empty_mask = values.str.strip() != ""
    orphan_mask = non_empty_mask & ~values.isin(valid_keys)
    affected_count = int(orphan_mask.sum())
    if affected_count == 0:
        return None

    sample_values = values[orphan_mask].unique()[:MAX_SAMPLE_VALUES].tolist()
    return RuleViolation(
        kind=FindingKind.RULE_VIOLATION,
        rule=rule,
        evidence={
            "field": field,
            "reference_set": reference_set_id,
            "affected_record_count": affected_count,
            "total_record_count": len(df),
            "sample_offending_values": sample_values,
        },
    )
