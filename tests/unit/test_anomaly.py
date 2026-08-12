"""Unit tests for the volume-anomaly and schema-drift detectors."""

from __future__ import annotations

import pandas as pd

from src.anomaly import schema_drift, volume
from src.models.baseline_profile import BaselineProfile
from src.models.data_source import SchemaField


class TestVolumeAnomaly:
    def test_insufficient_history_returns_none(self):
        baseline = BaselineProfile(data_source_id="claims", run_count=1)
        assert volume.check(500, baseline, zscore_threshold=2.5, min_runs=3) is None

    def test_spike_flagged(self):
        baseline = BaselineProfile(
            data_source_id="claims", run_count=10, volume_rolling_mean=100.0, volume_rolling_stddev=5.0
        )
        v = volume.check(500, baseline, zscore_threshold=2.5, min_runs=3)
        assert v is not None
        assert v.evidence["direction"] == "spike"
        assert v.evidence["zscore"] == 80.0

    def test_drop_flagged(self):
        baseline = BaselineProfile(
            data_source_id="claims", run_count=10, volume_rolling_mean=100.0, volume_rolling_stddev=5.0
        )
        v = volume.check(10, baseline, zscore_threshold=2.5, min_runs=3)
        assert v is not None
        assert v.evidence["direction"] == "drop"

    def test_within_threshold_returns_none(self):
        baseline = BaselineProfile(
            data_source_id="claims", run_count=10, volume_rolling_mean=100.0, volume_rolling_stddev=5.0
        )
        assert volume.check(102, baseline, zscore_threshold=2.5, min_runs=3) is None

    def test_zero_stddev_exact_match_returns_none(self):
        baseline = BaselineProfile(
            data_source_id="claims", run_count=10, volume_rolling_mean=100.0, volume_rolling_stddev=0.0
        )
        assert volume.check(100, baseline, zscore_threshold=2.5, min_runs=3) is None

    def test_zero_stddev_any_deviation_flagged(self):
        baseline = BaselineProfile(
            data_source_id="claims", run_count=10, volume_rolling_mean=100.0, volume_rolling_stddev=0.0
        )
        v = volume.check(101, baseline, zscore_threshold=2.5, min_runs=3)
        assert v is not None
        assert v.evidence["zscore"] is None


class TestSchemaDrift:
    def test_no_baseline_schema_returns_none(self):
        baseline = BaselineProfile(data_source_id="claims")
        df = pd.DataFrame({"A": ["1"]})
        assert schema_drift.check(df, baseline) is None

    def test_added_and_removed_fields_flagged(self):
        baseline = BaselineProfile(
            data_source_id="claims",
            last_known_schema=[
                SchemaField(field_name="A", type="string", required=True),
                SchemaField(field_name="B", type="string", required=True),
            ],
        )
        df = pd.DataFrame({"A": ["1"], "C": ["2"]})
        v = schema_drift.check(df, baseline)
        assert v is not None
        assert v.evidence["added_fields"] == ["C"]
        assert v.evidence["removed_fields"] == ["B"]

    def test_identical_structure_returns_none(self):
        baseline = BaselineProfile(
            data_source_id="claims",
            last_known_schema=[SchemaField(field_name="A", type="string", required=True)],
        )
        df = pd.DataFrame({"A": ["1"]})
        assert schema_drift.check(df, baseline) is None
