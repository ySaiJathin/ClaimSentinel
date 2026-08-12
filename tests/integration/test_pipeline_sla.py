"""Integration test for quickstart.md Scenario 2, part 1: SLA risk is detected
(User Story 2 / SC-003).
"""

from __future__ import annotations

from pathlib import Path

import yaml

from src.cli.main import app
from src.persistence import repository as repo
from src.persistence.db import get_engine

REFERENCE_DIR = Path("config/reference")


def _write_late_config(tmp_path: Path) -> Path:
    """A copy of claims.yaml with an expected_by early enough that 'now' is always late."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    data = yaml.safe_load(Path("config/data_sources/claims.yaml").read_text())
    data["sla_schedule"]["expected_by"] = "00:01"
    (config_dir / "claims.yaml").write_text(yaml.safe_dump(data))
    return config_dir


def test_sla_risk_finding_fires_when_batch_is_late(tmp_path: Path):
    config_dir = _write_late_config(tmp_path)
    db_path = tmp_path / "monitor.db"

    app(
        [
            "run",
            "--source",
            "claims",
            "--batch",
            "data/fixtures/claims_seeded.csv",
            "--config-dir",
            str(config_dir),
            "--reference-dir",
            str(REFERENCE_DIR),
            "--db-path",
            str(db_path),
        ]
    )

    engine = get_engine(db_path)
    sla_findings = repo.list_findings(engine, data_source_id="claims", kind="sla_risk")
    assert len(sla_findings) == 1
    assert sla_findings[0].evidence["status"] == "late"
    assert sla_findings[0].root_cause_explanation.strip()
    assert sla_findings[0].recommended_fix.strip()

    run = repo.list_pipeline_runs(engine, "claims")[0]
    assert run.sla_status.value == "late"


def test_sla_risk_finding_fires_when_batch_is_missing(tmp_path: Path):
    config_dir = _write_late_config(tmp_path)
    db_path = tmp_path / "monitor.db"
    missing_batch = tmp_path / "does_not_exist.csv"

    exit_code = app(
        [
            "run",
            "--source",
            "claims",
            "--batch",
            str(missing_batch),
            "--config-dir",
            str(config_dir),
            "--reference-dir",
            str(REFERENCE_DIR),
            "--db-path",
            str(db_path),
        ]
    )
    assert exit_code == 1

    engine = get_engine(db_path)
    sla_findings = repo.list_findings(engine, data_source_id="claims", kind="sla_risk")
    assert len(sla_findings) == 1
    assert sla_findings[0].evidence["status"] == "missing"
    assert sla_findings[0].severity.value == "critical"

    run = repo.list_pipeline_runs(engine, "claims")[0]
    assert run.sla_status.value == "missing"
    assert run.status.value == "critical"
