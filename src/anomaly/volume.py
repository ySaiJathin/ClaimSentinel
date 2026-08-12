"""Volume-anomaly detector: flags a batch's record count as an outlier against BaselineProfile."""

from __future__ import annotations

from src.models.baseline_profile import BaselineProfile
from src.models.finding import FindingKind
from src.rules.types import RuleViolation


def check(
    record_count: int, baseline: BaselineProfile, zscore_threshold: float, min_runs: int
) -> RuleViolation | None:
    if not baseline.has_sufficient_history(min_runs):
        return None  # insufficient_baseline is handled separately by the orchestrator

    if baseline.volume_rolling_stddev == 0:
        if record_count == baseline.volume_rolling_mean:
            return None
        zscore = None  # undefined with zero variance; still worth flagging as a hard mismatch
    else:
        zscore = (record_count - baseline.volume_rolling_mean) / baseline.volume_rolling_stddev
        if abs(zscore) < zscore_threshold:
            return None

    return RuleViolation(
        kind=FindingKind.VOLUME_ANOMALY,
        evidence={
            "observed_record_count": record_count,
            "expected_mean": baseline.volume_rolling_mean,
            "expected_stddev": baseline.volume_rolling_stddev,
            "zscore": zscore,
            "zscore_threshold": zscore_threshold,
            "direction": "spike" if record_count > baseline.volume_rolling_mean else "drop",
        },
    )
