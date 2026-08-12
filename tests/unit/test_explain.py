"""Unit tests for the explanation template library (SC-004: never empty) and the
optional LLM enrichment layer's fallback behavior.
"""

from __future__ import annotations

import sys
import types
import uuid
from types import SimpleNamespace

import pytest

from src.explain.generate import to_finding
from src.explain.llm_enrichment import enrich
from src.explain.templates import explain
from src.models.finding import ExplanationSource, FindingKind
from src.models.rule import DataQualityRule, RuleType, Severity
from src.rules.types import RuleViolation

RULE_VIOLATION_CASES = [
    (
        RuleType.COMPLETENESS,
        {"field": "BENE_ID", "affected_record_count": 1, "total_record_count": 10},
    ),
    (
        RuleType.VALIDITY,
        {
            "field": "ICD_DGNS_CD1",
            "affected_record_count": 1,
            "total_record_count": 10,
            "sample_offending_values": ["BAD"],
        },
    ),
    (
        RuleType.UNIQUENESS,
        {"key_fields": ["CLM_ID"], "affected_record_count": 2, "total_record_count": 10},
    ),
    (
        RuleType.REFERENTIAL_INTEGRITY,
        {
            "field": "PRVDR_NUM",
            "reference_set": "provider_crosswalk",
            "affected_record_count": 1,
            "total_record_count": 10,
            "sample_offending_values": ["999999"],
        },
    ),
]

KIND_CASES = [
    (FindingKind.REFERENCE_SET_STALE, {"reference_set": "rs", "refreshed_at": "2020-01-01", "staleness_window_days": 30}),
    (FindingKind.PARSE_FAILURE, {"reason": "wrong delimiter"}),
    (FindingKind.SLA_RISK, {"status": "missing", "expected_by": "06:00", "frequency": "daily", "data_source_id": "claims"}),
    (FindingKind.SLA_RISK, {"status": "late", "expected_by": "06:00", "actual_time": "09:00", "elapsed_delay_minutes": 180}),
    (FindingKind.VOLUME_ANOMALY, {"observed_record_count": 500, "expected_mean": 100.0, "expected_stddev": 5.0, "direction": "spike"}),
    (FindingKind.SCHEMA_DRIFT, {"added_fields": ["X"], "removed_fields": ["Y"]}),
    (FindingKind.INSUFFICIENT_BASELINE, {"current_run_count": 1, "min_runs_required": 3}),
]


@pytest.mark.parametrize("rule_type,evidence", RULE_VIOLATION_CASES)
def test_rule_violation_templates_never_empty(rule_type, evidence):
    rule = DataQualityRule(id="r1", type=rule_type, target_field="X", severity=Severity.WARNING)
    explanation, fix = explain(FindingKind.RULE_VIOLATION, evidence, rule)
    assert explanation.strip()
    assert fix.strip()


@pytest.mark.parametrize("kind,evidence", KIND_CASES)
def test_kind_templates_never_empty(kind, evidence):
    explanation, fix = explain(kind, evidence, None)
    assert explanation.strip()
    assert fix.strip()


def test_unanticipated_combination_falls_back_to_generic_non_empty_pair():
    # RULE_VIOLATION with rule=None isn't in _RULE_TYPE_TEMPLATES or _KIND_TEMPLATES,
    # exercising the generic fallback branch.
    explanation, fix = explain(FindingKind.RULE_VIOLATION, {"anything": 1}, None)
    assert explanation.strip()
    assert fix.strip()


def test_to_finding_severity_precedence_violation_overrides_rule_and_kind_default():
    rule = DataQualityRule(id="r1", type=RuleType.COMPLETENESS, target_field="X", severity=Severity.WARNING)
    violation = RuleViolation(
        kind=FindingKind.RULE_VIOLATION,
        rule=rule,
        severity=Severity.CRITICAL,  # explicit override should win over rule.severity
        evidence={"field": "X", "affected_record_count": 1, "total_record_count": 1},
    )
    finding = to_finding(violation, uuid.uuid4(), "claims")
    assert finding.severity == Severity.CRITICAL


def test_to_finding_falls_back_to_rule_severity_when_no_override():
    rule = DataQualityRule(id="r1", type=RuleType.COMPLETENESS, target_field="X", severity=Severity.WARNING)
    violation = RuleViolation(
        kind=FindingKind.RULE_VIOLATION,
        rule=rule,
        evidence={"field": "X", "affected_record_count": 1, "total_record_count": 1},
    )
    finding = to_finding(violation, uuid.uuid4(), "claims")
    assert finding.severity == Severity.WARNING


def test_to_finding_falls_back_to_kind_default_when_no_rule():
    violation = RuleViolation(
        kind=FindingKind.INSUFFICIENT_BASELINE,
        evidence={"current_run_count": 0, "min_runs_required": 3},
    )
    finding = to_finding(violation, uuid.uuid4(), "claims")
    assert finding.severity == Severity.INFO


class TestLlmEnrichmentFallback:
    def _finding(self, uuid_val=None):
        from src.models.finding import Finding

        return Finding(
            pipeline_run_id=uuid_val or uuid.uuid4(),
            data_source_id="claims",
            kind=FindingKind.RULE_VIOLATION,
            severity=Severity.WARNING,
            summary="x",
            root_cause_explanation="template explanation",
            recommended_fix="template fix",
        )

    def test_noop_without_api_key(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        original = self._finding()
        result = enrich(original)
        assert result is original
        assert result.explanation_source == ExplanationSource.TEMPLATE

    def test_noop_when_package_unavailable(self, monkeypatch: pytest.MonkeyPatch):
        # In this project's environment the `anthropic` package isn't installed at
        # all, so passing an explicit key here exercises the real ImportError path.
        result = enrich(self._finding(), api_key="fake-key")
        assert result.root_cause_explanation == "template explanation"
        assert result.explanation_source == ExplanationSource.TEMPLATE

    def test_enrichment_applied_on_success(self, monkeypatch: pytest.MonkeyPatch):
        fake_response = SimpleNamespace(
            content=[SimpleNamespace(text="EXPLANATION: rewritten explanation\nFIX: rewritten fix")]
        )

        class FakeMessages:
            def create(self, **kwargs):
                return fake_response

        class FakeAnthropic:
            def __init__(self, api_key):
                self.messages = FakeMessages()

        fake_module = types.ModuleType("anthropic")
        fake_module.Anthropic = FakeAnthropic
        monkeypatch.setitem(sys.modules, "anthropic", fake_module)

        result = enrich(self._finding(), api_key="fake-key")
        assert result.root_cause_explanation == "rewritten explanation"
        assert result.recommended_fix == "rewritten fix"
        assert result.explanation_source == ExplanationSource.TEMPLATE_LLM

    def test_enrichment_failure_falls_back_to_template(self, monkeypatch: pytest.MonkeyPatch):
        class FakeMessages:
            def create(self, **kwargs):
                raise RuntimeError("network error")

        class FakeAnthropic:
            def __init__(self, api_key):
                self.messages = FakeMessages()

        fake_module = types.ModuleType("anthropic")
        fake_module.Anthropic = FakeAnthropic
        monkeypatch.setitem(sys.modules, "anthropic", fake_module)

        original = self._finding()
        result = enrich(original, api_key="fake-key")
        assert result is original
        assert result.root_cause_explanation == "template explanation"
        assert result.explanation_source == ExplanationSource.TEMPLATE
