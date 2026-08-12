"""Integration test for quickstart.md Scenario 3: rules are configurable without
code changes (User Story 3 / SC-005).
"""

from __future__ import annotations

from pathlib import Path

import yaml

from src.cli.main import app
from src.persistence import repository as repo
from src.persistence.db import get_engine

REFERENCE_DIR = Path("config/reference")


def test_new_rule_and_tightened_threshold_take_effect_without_code_change(tmp_path: Path):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    db_path = tmp_path / "monitor.db"

    original_config_path = config_dir / "claims.yaml"

    # Step 1: run against the *original* config — the not-yet-added rule must not fire.
    data = yaml.safe_load(Path("config/data_sources/claims.yaml").read_text())
    data["sla_schedule"]["expected_by"] = "23:59"  # avoid unrelated sla_risk noise
    original_config_path.write_text(yaml.safe_dump(data))

    batch = tmp_path / "batch.csv"
    batch.write_text(
        "BENE_ID|CLM_ID|CLM_FROM_DT|ICD_DGNS_CD1|HCPCS_CD|PRVDR_NUM|CLM_PMT_AMT|FI_NUM|AT_PHYSN_UPIN\n"
        "20000000001|900000001|2026-07-01|E1140|99213|100001|-50.00||\n"
        "20000000002|900000002|2026-07-01|I509|99214|100002|75.00||\n"
    )

    common_args = [
        "--config-dir",
        str(config_dir),
        "--reference-dir",
        str(REFERENCE_DIR),
        "--db-path",
        str(db_path),
    ]
    app(["run", "--source", "claims", "--batch", str(batch), *common_args])

    engine = get_engine(db_path)
    before_findings = repo.list_findings(engine, data_source_id="claims", kind="rule_violation")
    assert "clm_pmt_amt_positive" not in {f.rule_id for f in before_findings}

    # Step 2: a data engineer edits the YAML config only — no source file is touched —
    # adding a new validity rule and tightening the volume anomaly threshold.
    data["rules"].append(
        {
            "id": "clm_pmt_amt_positive",
            "type": "validity",
            "target_field": "CLM_PMT_AMT",
            "condition": {"min": 0},
            "severity": "warning",
        }
    )
    data["anomaly_detection"]["volume_zscore_threshold"] = 1.0
    original_config_path.write_text(yaml.safe_dump(data))

    # `monitor rules validate` picks up the new rule immediately (no restart, no cache).
    exit_code = app(["rules", "validate", "--source", "claims", *common_args[:4]])
    assert exit_code == 0

    from src.rules.config_loader import load_rule_config

    reloaded = load_rule_config(original_config_path, reference_dir=REFERENCE_DIR)
    assert reloaded.anomaly_detection.volume_zscore_threshold == 1.0
    assert any(r.id == "clm_pmt_amt_positive" for r in reloaded.rules)

    # Step 3: the very next run enforces the new rule against the same batch.
    app(["run", "--source", "claims", "--batch", str(batch), *common_args])

    after_findings = repo.list_findings(engine, data_source_id="claims", kind="rule_violation")
    new_rule_findings = [f for f in after_findings if f.rule_id == "clm_pmt_amt_positive"]
    assert len(new_rule_findings) == 1
    assert new_rule_findings[0].evidence["sample_offending_values"] == ["-50.00"]
    assert new_rule_findings[0].root_cause_explanation.strip()
    assert new_rule_findings[0].recommended_fix.strip()
