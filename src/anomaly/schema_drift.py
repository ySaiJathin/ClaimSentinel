"""Schema-drift detector: flags added/removed fields vs BaselineProfile.last_known_schema.

Scope note: the ingestion loader reads every field as a string (src/ingestion/loader.py)
so validity rules can regex-match raw values, so this detector compares field
*presence*, not inferred type — a real type change (e.g. a column that used to hold
integers now holds text) is out of scope for this prototype.
"""

from __future__ import annotations

import pandas as pd

from src.models.baseline_profile import BaselineProfile
from src.models.finding import FindingKind
from src.rules.types import RuleViolation


def check(df: pd.DataFrame, baseline: BaselineProfile) -> RuleViolation | None:
    if not baseline.last_known_schema:
        return None  # no baseline schema yet — insufficient_baseline handled separately

    known_names = {f.field_name for f in baseline.last_known_schema}
    current_names = set(df.columns)

    added = sorted(current_names - known_names)
    removed = sorted(known_names - current_names)
    if not added and not removed:
        return None

    return RuleViolation(
        kind=FindingKind.SCHEMA_DRIFT,
        evidence={"added_fields": added, "removed_fields": removed},
    )
