"""Integration test for quickstart.md Scenario 1: rule violations produce explained,
fixable findings (User Story 1 / SC-002, SC-004).
"""

from __future__ import annotations

from pathlib import Path

from src.cli.main import app
from src.persistence import repository as repo
from src.persistence.db import get_engine

REFERENCE_DIR = Path("config/reference")


def test_claims_seeded_batch_produces_all_expected_finding_types(tmp_path: Path):
    db_path = tmp_path / "monitor.db"

    exit_code = app(
        [
            "run",
            "--source",
            "claims",
            "--batch",
            "data/fixtures/claims_seeded.csv",
            "--reference-dir",
            str(REFERENCE_DIR),
            "--db-path",
            str(db_path),
        ]
    )
    # A batch with critical findings exits non-zero (contracts/cli-contract.md).
    assert exit_code == 1

    engine = get_engine(db_path)
    findings = repo.list_findings(engine, data_source_id="claims")

    # This run also produces sla_risk/insufficient_baseline findings (User Story 2,
    # exercised in tests/integration/test_pipeline_sla.py and test_pipeline_anomaly.py)
    # — here we only assert on the rule_violation findings this fixture was seeded for.
    rule_violation_ids = {f.rule_id for f in findings if f.kind.value == "rule_violation"}
    assert rule_violation_ids == {
        "bene_id_required",
        "diagnosis_code_valid",
        "no_duplicate_claims",
        "provider_must_exist",
    }, f"expected all four seeded defects to be flagged, got rule_ids={rule_violation_ids}"

    for f in findings:
        assert f.root_cause_explanation.strip()
        assert f.recommended_fix.strip()
        assert f.evidence  # every finding carries drill-down evidence (FR-013)

    runs = repo.list_pipeline_runs(engine, "claims")
    assert len(runs) == 1
    assert runs[0].record_count == 8
    assert runs[0].status.value == "critical"


def test_pharmacy_and_prior_auth_seeded_batches_flag_their_defect(tmp_path: Path):
    db_path = tmp_path / "monitor.db"

    app(
        [
            "run",
            "--source",
            "pharmacy",
            "--batch",
            "data/fixtures/pharmacy_seeded.csv",
            "--reference-dir",
            str(REFERENCE_DIR),
            "--db-path",
            str(db_path),
        ]
    )
    app(
        [
            "run",
            "--source",
            "prior_auth",
            "--batch",
            "data/fixtures/prior_auth_seeded.csv",
            "--reference-dir",
            str(REFERENCE_DIR),
            "--db-path",
            str(db_path),
        ]
    )

    engine = get_engine(db_path)

    pharmacy_findings = repo.list_findings(engine, data_source_id="pharmacy")
    pharmacy_rule_violations = {
        f.rule_id for f in pharmacy_findings if f.kind.value == "rule_violation"
    }
    assert pharmacy_rule_violations == {"ndc_code_must_exist"}

    prior_auth_findings = repo.list_findings(engine, data_source_id="prior_auth")
    prior_auth_rule_violations = {
        f.rule_id for f in prior_auth_findings if f.kind.value == "rule_violation"
    }
    assert prior_auth_rule_violations == {"provider_must_exist"}
