"""Integration test for quickstart.md Scenario 2, part 2: volume and schema anomalies
are detected once a baseline is established (User Story 2).
"""

from __future__ import annotations

from pathlib import Path

import yaml

from src.cli.main import app
from src.persistence import repository as repo
from src.persistence.db import get_engine

REFERENCE_DIR = Path("config/reference")
FULL_COLS = [
    "BENE_ID",
    "CLM_ID",
    "CLM_FROM_DT",
    "ICD_DGNS_CD1",
    "HCPCS_CD",
    "PRVDR_NUM",
    "CLM_PMT_AMT",
    "FI_NUM",
    "AT_PHYSN_UPIN",
]


def _write_fast_baseline_config(tmp_path: Path) -> Path:
    """SLA far enough in the future to avoid sla_risk noise; a low min_runs_for_baseline
    so the test doesn't need dozens of runs to establish one."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    data = yaml.safe_load(Path("config/data_sources/claims.yaml").read_text())
    data["sla_schedule"]["expected_by"] = "23:59"
    data["anomaly_detection"]["min_runs_for_baseline"] = 2
    (config_dir / "claims.yaml").write_text(yaml.safe_dump(data))
    return config_dir


def _make_batch(path: Path, n: int, columns: list[str]) -> None:
    lines = ["|".join(columns)]
    for i in range(n):
        row = {
            "BENE_ID": f"2000000{i:04d}",
            "CLM_ID": f"90000{i:05d}",
            "CLM_FROM_DT": "2026-07-01",
            "ICD_DGNS_CD1": "E1140",
            "HCPCS_CD": "99213",
            "PRVDR_NUM": "100001",
            "CLM_PMT_AMT": "100.00",
            "FI_NUM": "",
            "AT_PHYSN_UPIN": "",
        }
        lines.append("|".join(row[c] for c in columns))
    path.write_text("\n".join(lines) + "\n")


def test_volume_and_schema_anomalies_fire_once_baseline_established(tmp_path: Path):
    config_dir = _write_fast_baseline_config(tmp_path)
    db_path = tmp_path / "monitor.db"

    common_args = [
        "--config-dir",
        str(config_dir),
        "--reference-dir",
        str(REFERENCE_DIR),
        "--db-path",
        str(db_path),
    ]

    # Establish a baseline with 3 normal, defect-free, constant-volume runs.
    for i in range(3):
        batch = tmp_path / f"batch_{i}.csv"
        _make_batch(batch, 100, FULL_COLS)
        app(["run", "--source", "claims", "--batch", str(batch), *common_args])

    engine = get_engine(db_path)
    baseline = repo.get_baseline_profile(engine, "claims")
    assert baseline.run_count == 3
    assert baseline.volume_rolling_mean == 100.0

    # A volume spike should now be flagged.
    spike_batch = tmp_path / "spike.csv"
    _make_batch(spike_batch, 500, FULL_COLS)
    app(["run", "--source", "claims", "--batch", str(spike_batch), *common_args])

    volume_findings = repo.list_findings(engine, data_source_id="claims", kind="volume_anomaly")
    assert len(volume_findings) == 1
    assert volume_findings[0].evidence["observed_record_count"] == 500
    assert volume_findings[0].evidence["direction"] == "spike"
    assert volume_findings[0].root_cause_explanation.strip()
    assert volume_findings[0].recommended_fix.strip()

    # A batch missing a previously-present column should flag schema drift.
    drift_batch = tmp_path / "drift.csv"
    drift_cols = [c for c in FULL_COLS if c != "HCPCS_CD"]
    _make_batch(drift_batch, 100, drift_cols)
    app(["run", "--source", "claims", "--batch", str(drift_batch), *common_args])

    schema_findings = repo.list_findings(engine, data_source_id="claims", kind="schema_drift")
    assert len(schema_findings) == 1
    assert "HCPCS_CD" in schema_findings[0].evidence["removed_fields"]
    assert schema_findings[0].root_cause_explanation.strip()
    assert schema_findings[0].recommended_fix.strip()


def test_first_run_produces_insufficient_baseline_not_a_false_anomaly(tmp_path: Path):
    config_dir = _write_fast_baseline_config(tmp_path)
    db_path = tmp_path / "monitor.db"
    batch = tmp_path / "first.csv"
    _make_batch(batch, 100, FULL_COLS)

    app(
        [
            "run",
            "--source",
            "claims",
            "--batch",
            str(batch),
            "--config-dir",
            str(config_dir),
            "--reference-dir",
            str(REFERENCE_DIR),
            "--db-path",
            str(db_path),
        ]
    )

    engine = get_engine(db_path)
    findings = repo.list_findings(engine, data_source_id="claims")
    kinds = {f.kind.value for f in findings}
    assert "insufficient_baseline" in kinds
    assert "volume_anomaly" not in kinds
    assert "schema_drift" not in kinds
