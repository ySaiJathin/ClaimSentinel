"""Contract test for contracts/rule-config-schema.md.

Asserts a valid config loads successfully and each of the 7 documented
validation rules rejects a config that violates it, with a specific error.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from src.rules.config_loader import RuleConfigValidationError, load_rule_config

VALID_CONFIG: dict = {
    "id": "claims",
    "display_name": "Institutional Claims",
    "domain": "claims",
    "expected_schema": [
        {"field_name": "BENE_ID", "type": "string", "required": True},
        {"field_name": "CLM_ID", "type": "string", "required": True},
        {"field_name": "PRVDR_NUM", "type": "string", "required": True},
        {"field_name": "FI_NUM", "type": "string", "required": False, "always_blank": True},
    ],
    "sla_schedule": {"frequency": "daily", "expected_by": "06:00"},
    "reference_sets": ["provider_crosswalk"],
    "rules": [
        {"id": "bene_id_required", "type": "completeness", "target_field": "BENE_ID", "severity": "critical"},
        {
            "id": "provider_must_exist",
            "type": "referential_integrity",
            "target_field": "PRVDR_NUM",
            "condition": {"reference_set": "provider_crosswalk", "reference_key": "PRVDR_NUM"},
            "severity": "critical",
        },
    ],
    "anomaly_detection": {"volume_zscore_threshold": 2.5, "baseline_window_runs": 14, "min_runs_for_baseline": 3},
}


@pytest.fixture
def reference_dir(tmp_path: Path) -> Path:
    ref_dir = tmp_path / "reference"
    ref_dir.mkdir()
    (ref_dir / "provider_crosswalk.csv").write_text("PRVDR_NUM\n123456\n")
    return ref_dir


def _write_config(tmp_path: Path, overrides: dict | None = None, config: dict | None = None) -> Path:
    data = dict(config if config is not None else VALID_CONFIG)
    if overrides:
        data.update(overrides)
    path = tmp_path / "source.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_valid_config_loads_successfully(tmp_path: Path, reference_dir: Path):
    path = _write_config(tmp_path)
    loaded = load_rule_config(path, reference_dir=reference_dir)
    assert loaded.data_source.id == "claims"
    assert len(loaded.rules) == 2
    assert loaded.anomaly_detection.volume_zscore_threshold == 2.5


def test_rule1_missing_required_top_level_key(tmp_path: Path, reference_dir: Path):
    data = dict(VALID_CONFIG)
    del data["sla_schedule"]
    path = _write_config(tmp_path, config=data)
    with pytest.raises(RuleConfigValidationError) as exc_info:
        load_rule_config(path, reference_dir=reference_dir)
    assert any("sla_schedule" in e for e in exc_info.value.errors)


def test_rule2_target_field_not_in_expected_schema(tmp_path: Path, reference_dir: Path):
    data = dict(VALID_CONFIG)
    data["rules"] = [
        {"id": "bad_rule", "type": "completeness", "target_field": "NOT_A_REAL_FIELD", "severity": "critical"}
    ]
    path = _write_config(tmp_path, config=data)
    with pytest.raises(RuleConfigValidationError) as exc_info:
        load_rule_config(path, reference_dir=reference_dir)
    assert any("NOT_A_REAL_FIELD" in e for e in exc_info.value.errors)


def test_rule3_duplicate_rule_ids(tmp_path: Path, reference_dir: Path):
    data = dict(VALID_CONFIG)
    data["rules"] = [
        {"id": "dup", "type": "completeness", "target_field": "BENE_ID", "severity": "critical"},
        {"id": "dup", "type": "completeness", "target_field": "CLM_ID", "severity": "warning"},
    ]
    path = _write_config(tmp_path, config=data)
    with pytest.raises(RuleConfigValidationError) as exc_info:
        load_rule_config(path, reference_dir=reference_dir)
    assert any("not unique" in e for e in exc_info.value.errors)


def test_rule4_referential_integrity_reference_set_not_declared(tmp_path: Path, reference_dir: Path):
    data = dict(VALID_CONFIG)
    data["reference_sets"] = []  # provider_crosswalk no longer declared
    path = _write_config(tmp_path, config=data)
    with pytest.raises(RuleConfigValidationError) as exc_info:
        load_rule_config(path, reference_dir=reference_dir)
    assert any("not declared" in e for e in exc_info.value.errors)


def test_rule4_referential_integrity_reference_set_missing_file(tmp_path: Path):
    empty_ref_dir = tmp_path / "empty_reference"
    empty_ref_dir.mkdir()
    path = _write_config(tmp_path)
    with pytest.raises(RuleConfigValidationError) as exc_info:
        load_rule_config(path, reference_dir=empty_ref_dir)
    assert any("no matching file" in e for e in exc_info.value.errors)


def test_rule5_invalid_severity(tmp_path: Path, reference_dir: Path):
    data = dict(VALID_CONFIG)
    data["rules"] = [
        {"id": "bad_severity", "type": "completeness", "target_field": "BENE_ID", "severity": "catastrophic"}
    ]
    path = _write_config(tmp_path, config=data)
    with pytest.raises(RuleConfigValidationError):
        load_rule_config(path, reference_dir=reference_dir)


def test_rule6_invalid_config_not_partially_applied(tmp_path: Path, reference_dir: Path):
    data = dict(VALID_CONFIG)
    data["rules"] = [
        {"id": "dup", "type": "completeness", "target_field": "BENE_ID", "severity": "critical"},
        {"id": "dup", "type": "completeness", "target_field": "CLM_ID", "severity": "warning"},
    ]
    path = _write_config(tmp_path, config=data)
    with pytest.raises(RuleConfigValidationError):
        load_rule_config(path, reference_dir=reference_dir)
    # A failed load must not silently return a partially-built config to the caller.
    with pytest.raises(RuleConfigValidationError):
        load_rule_config(path, reference_dir=reference_dir)


def test_rule7_rule_targets_always_blank_field(tmp_path: Path, reference_dir: Path):
    data = dict(VALID_CONFIG)
    data["rules"] = [
        {"id": "bad_rule", "type": "completeness", "target_field": "FI_NUM", "severity": "warning"}
    ]
    path = _write_config(tmp_path, config=data)
    with pytest.raises(RuleConfigValidationError) as exc_info:
        load_rule_config(path, reference_dir=reference_dir)
    assert any("always_blank" in e for e in exc_info.value.errors)
