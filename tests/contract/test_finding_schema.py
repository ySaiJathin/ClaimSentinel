"""Contract test for contracts/finding-schema.md.

Every persisted Finding must have non-empty root_cause_explanation and
recommended_fix (SC-004), and always carry data_source_id/kind/severity for
dashboard filtering (FR-012).
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from src.explain.generate import to_finding
from src.ingestion.loader import load_batch
from src.rules.config_loader import load_rule_config
from src.rules.engine import run_rules

REFERENCE_DIR = Path("config/reference")


@pytest.mark.parametrize("source", ["claims", "pharmacy", "prior_auth"])
def test_every_finding_has_required_fields(source: str):
    loaded = load_rule_config(f"config/data_sources/{source}.yaml", reference_dir=REFERENCE_DIR)
    df = load_batch(f"data/fixtures/{source}_seeded.csv", loaded.data_source)
    run_id = uuid.uuid4()

    violations = run_rules(df, loaded.data_source, loaded.rules, REFERENCE_DIR)
    assert violations, f"expected the seeded {source} fixture to produce at least one violation"

    findings = [to_finding(v, run_id, source) for v in violations]
    for f in findings:
        assert f.root_cause_explanation.strip(), f"empty explanation for finding {f.id}"
        assert f.recommended_fix.strip(), f"empty recommended_fix for finding {f.id}"
        assert f.data_source_id == source
        assert f.kind is not None
        assert f.severity is not None


def test_finding_model_rejects_empty_explanation_or_fix():
    from src.models.finding import Finding, FindingKind
    from src.models.rule import Severity

    with pytest.raises(Exception):
        Finding(
            pipeline_run_id=uuid.uuid4(),
            data_source_id="claims",
            kind=FindingKind.RULE_VIOLATION,
            severity=Severity.CRITICAL,
            summary="x",
            root_cause_explanation="   ",
            recommended_fix="fix it",
        )
