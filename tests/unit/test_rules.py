"""Unit tests for each rule-engine check, exercised directly against small inline
DataFrames rather than the full fixture batches (see tests/integration for those).
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from src.models.data_source import Domain, SchemaField, SlaSchedule
from src.models.data_source import DataSource as DS
from src.models.rule import DataQualityRule, RuleType, Severity
from src.rules import completeness, referential_integrity, timeliness, uniqueness, validity


def _rule(**overrides) -> DataQualityRule:
    defaults = {
        "id": "r1",
        "type": RuleType.COMPLETENESS,
        "target_field": "FIELD",
        "condition": {},
        "severity": Severity.WARNING,
    }
    defaults.update(overrides)
    return DataQualityRule(**defaults)


class TestCompleteness:
    def test_flags_missing_values(self):
        df = pd.DataFrame({"FIELD": ["a", "", "b", "   "]})
        v = completeness.check(df, _rule(target_field="FIELD"))
        assert v is not None
        assert v.evidence["affected_record_count"] == 2
        assert v.evidence["total_record_count"] == 4

    def test_no_violation_when_all_present(self):
        df = pd.DataFrame({"FIELD": ["a", "b"]})
        assert completeness.check(df, _rule(target_field="FIELD")) is None

    def test_none_when_field_absent(self):
        df = pd.DataFrame({"OTHER": ["a"]})
        assert completeness.check(df, _rule(target_field="FIELD")) is None

    def test_none_when_no_target_field(self):
        df = pd.DataFrame({"FIELD": [""]})
        assert completeness.check(df, _rule(target_field=None)) is None


class TestValidity:
    def test_pattern(self):
        df = pd.DataFrame({"FIELD": ["E1140", "BAD", ""]})
        rule = _rule(type=RuleType.VALIDITY, condition={"pattern": "^[A-Z][0-9]{4}$"})
        v = validity.check(df, rule)
        assert v is not None
        assert v.evidence["affected_record_count"] == 1
        assert v.evidence["sample_offending_values"] == ["BAD"]

    def test_allowed_values(self):
        df = pd.DataFrame({"FIELD": ["approved", "denied", "unknown"]})
        rule = _rule(type=RuleType.VALIDITY, condition={"allowed_values": ["approved", "denied", "pending"]})
        v = validity.check(df, rule)
        assert v is not None
        assert v.evidence["affected_record_count"] == 1
        assert v.evidence["sample_offending_values"] == ["unknown"]

    def test_min_max(self):
        df = pd.DataFrame({"FIELD": ["10", "-5", "0", "not_a_number"]})
        rule = _rule(type=RuleType.VALIDITY, condition={"min": 0})
        v = validity.check(df, rule)
        assert v is not None
        # both "-5" (below min) and "not_a_number" (unparseable) are flagged
        assert v.evidence["affected_record_count"] == 2

    def test_no_condition_returns_none(self):
        df = pd.DataFrame({"FIELD": ["anything"]})
        assert validity.check(df, _rule(type=RuleType.VALIDITY, condition={})) is None

    def test_empty_values_are_not_flagged(self):
        df = pd.DataFrame({"FIELD": ["", ""]})
        rule = _rule(type=RuleType.VALIDITY, condition={"pattern": "^X$"})
        assert validity.check(df, rule) is None


class TestUniqueness:
    def test_flags_duplicates(self):
        df = pd.DataFrame({"ID": ["1", "1", "2"]})
        rule = _rule(type=RuleType.UNIQUENESS, target_field=None, condition={"key_fields": ["ID"]})
        v = uniqueness.check(df, rule)
        assert v is not None
        assert v.evidence["affected_record_count"] == 2

    def test_no_duplicates_returns_none(self):
        df = pd.DataFrame({"ID": ["1", "2", "3"]})
        rule = _rule(type=RuleType.UNIQUENESS, target_field=None, condition={"key_fields": ["ID"]})
        assert uniqueness.check(df, rule) is None

    def test_missing_key_fields_returns_none(self):
        df = pd.DataFrame({"ID": ["1"]})
        rule = _rule(type=RuleType.UNIQUENESS, target_field=None, condition={"key_fields": []})
        assert uniqueness.check(df, rule) is None


class TestReferentialIntegrity:
    def test_flags_orphaned_values(self, tmp_path: Path):
        ref_dir = tmp_path / "reference"
        ref_dir.mkdir()
        (ref_dir / "providers.csv").write_text("PRVDR_NUM\n100001\n100002\n")

        df = pd.DataFrame({"PRVDR_NUM": ["100001", "999999"]})
        rule = _rule(
            type=RuleType.REFERENTIAL_INTEGRITY,
            target_field="PRVDR_NUM",
            condition={"reference_set": "providers", "reference_key": "PRVDR_NUM"},
        )
        v = referential_integrity.check(df, rule, ref_dir)
        assert v is not None
        assert v.evidence["affected_record_count"] == 1
        assert v.evidence["sample_offending_values"] == ["999999"]

    def test_no_orphans_returns_none(self, tmp_path: Path):
        ref_dir = tmp_path / "reference"
        ref_dir.mkdir()
        (ref_dir / "providers.csv").write_text("PRVDR_NUM\n100001\n")
        df = pd.DataFrame({"PRVDR_NUM": ["100001"]})
        rule = _rule(
            type=RuleType.REFERENTIAL_INTEGRITY,
            target_field="PRVDR_NUM",
            condition={"reference_set": "providers", "reference_key": "PRVDR_NUM"},
        )
        assert referential_integrity.check(df, rule, ref_dir) is None

    def test_stale_reference_set_flags_instead_of_lookup(self, tmp_path: Path):
        ref_dir = tmp_path / "reference"
        ref_dir.mkdir()
        ref_file = ref_dir / "providers.csv"
        ref_file.write_text("PRVDR_NUM\n100001\n")
        # Backdate the file well beyond the staleness window.
        old_time = datetime(2000, 1, 1).timestamp()
        os.utime(ref_file, (old_time, old_time))

        df = pd.DataFrame({"PRVDR_NUM": ["999999"]})  # would be an orphan if checked
        rule = _rule(
            type=RuleType.REFERENTIAL_INTEGRITY,
            target_field="PRVDR_NUM",
            condition={"reference_set": "providers", "reference_key": "PRVDR_NUM"},
        )
        v = referential_integrity.check(df, rule, ref_dir)
        assert v is not None
        assert v.kind.value == "reference_set_stale"


def _data_source(expected_by: str = "06:00") -> DS:
    return DS(
        id="claims",
        display_name="Claims",
        domain=Domain.CLAIMS,
        expected_schema=[SchemaField(field_name="BENE_ID", type="string", required=True)],
        sla_schedule=SlaSchedule(frequency="daily", expected_by=expected_by),
        rule_set_ref="x",
    )


class TestTimeliness:
    def test_on_time(self):
        ds = _data_source(expected_by="12:00")
        status, v = timeliness.evaluate_sla(ds, datetime(2026, 1, 1, 6, 0), batch_found=True)
        assert status.value == "on_time"
        assert v is None

    def test_late(self):
        ds = _data_source(expected_by="06:00")
        status, v = timeliness.evaluate_sla(ds, datetime(2026, 1, 1, 9, 0), batch_found=True)
        assert status.value == "late"
        assert v is not None
        assert v.evidence["elapsed_delay_minutes"] == 180
        assert v.severity == Severity.WARNING

    def test_missing(self):
        ds = _data_source(expected_by="06:00")
        status, v = timeliness.evaluate_sla(ds, datetime(2026, 1, 1, 9, 0), batch_found=False)
        assert status.value == "missing"
        assert v is not None
        assert v.evidence["status"] == "missing"
        assert v.severity == Severity.CRITICAL
