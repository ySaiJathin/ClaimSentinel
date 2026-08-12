"""Root-cause explanation + recommended-fix template library.

One deterministic template per rule type / finding kind so every Finding has a
non-empty explanation and fix even with no LLM access (SC-004; plan.md Constraints
require this to work offline). Optional LLM enrichment (src/explain/llm_enrichment.py,
Phase 6) rewrites this output — it never replaces it as the source of truth.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.models.finding import FindingKind
from src.models.rule import DataQualityRule, RuleType

TemplateFn = Callable[[dict[str, Any]], tuple[str, str]]


def _pct(affected: int, total: int) -> float:
    return (affected / total * 100) if total else 0.0


def _completeness(evidence: dict[str, Any]) -> tuple[str, str]:
    field = evidence["field"]
    affected = evidence["affected_record_count"]
    total = evidence["total_record_count"]
    explanation = (
        f"{affected} of {total} records ({_pct(affected, total):.1f}%) are missing a value "
        f"for the required field '{field}'. This pattern typically indicates the upstream "
        f"extract dropped that column for those records, or the source system allows nulls "
        f"where this monitor expects a value."
    )
    fix = (
        f"Check the upstream extraction job that produces '{field}' for the affected "
        f"records; if the source system legitimately allows nulls here, quarantine or "
        f"backfill the affected records rather than loading them as-is."
    )
    return explanation, fix


def _validity(evidence: dict[str, Any]) -> tuple[str, str]:
    field = evidence["field"]
    affected = evidence["affected_record_count"]
    total = evidence["total_record_count"]
    samples = evidence.get("sample_offending_values", [])
    explanation = (
        f"{affected} of {total} records ({_pct(affected, total):.1f}%) have a value in "
        f"'{field}' that falls outside the expected format or value set (examples: "
        f"{samples}). This pattern — isolated invalid values rather than a full-field "
        f"failure — typically indicates a stale reference/code table or a truncated or "
        f"mis-mapped source field."
    )
    fix = (
        f"Review the sample offending values in '{field}' against the current code/value "
        f"reference; refresh it if out of date, or quarantine the affected records for "
        f"manual review if the values are simply invalid."
    )
    return explanation, fix


def _uniqueness(evidence: dict[str, Any]) -> tuple[str, str]:
    key_fields = evidence["key_fields"]
    affected = evidence["affected_record_count"]
    total = evidence["total_record_count"]
    explanation = (
        f"{affected} of {total} records share a duplicate value across key field(s) "
        f"{key_fields}. This usually indicates the same file was ingested more than once, "
        f"or an upstream job re-emitted records without deduplication."
    )
    fix = (
        f"Confirm whether this batch was previously ingested; if so, deduplicate on "
        f"{key_fields} before loading, or fix the upstream job that is producing "
        f"duplicate records."
    )
    return explanation, fix


def _referential_integrity(evidence: dict[str, Any]) -> tuple[str, str]:
    field = evidence["field"]
    reference_set = evidence["reference_set"]
    affected = evidence["affected_record_count"]
    total = evidence["total_record_count"]
    samples = evidence.get("sample_offending_values", [])
    explanation = (
        f"{affected} of {total} records ({_pct(affected, total):.1f}%) have a value in "
        f"'{field}' (examples: {samples}) that is not present in the '{reference_set}' "
        f"reference set. This pattern typically indicates the reference set is out of "
        f"date rather than an upstream extraction failure."
    )
    fix = (
        f"Refresh the '{reference_set}' reference set from its source before re-running; "
        f"if the count persists after refresh, quarantine the affected records for manual "
        f"review rather than blocking the full batch."
    )
    return explanation, fix


def _reference_set_stale(evidence: dict[str, Any]) -> tuple[str, str]:
    reference_set = evidence["reference_set"]
    refreshed_at = evidence["refreshed_at"]
    window = evidence["staleness_window_days"]
    explanation = (
        f"The '{reference_set}' reference set was last refreshed at {refreshed_at}, which "
        f"is beyond the {window}-day staleness window. Referential-integrity checks "
        f"against it were skipped this run to avoid falsely flagging every lookup as a "
        f"broken reference."
    )
    fix = (
        f"Refresh the '{reference_set}' reference set from its source, then re-run this "
        f"data source."
    )
    return explanation, fix


def _parse_failure(evidence: dict[str, Any]) -> tuple[str, str]:
    reason = evidence.get("reason", "unknown parse error")
    explanation = (
        f"The batch file could not be parsed at all ({reason}). This is typically caused "
        f"by the wrong delimiter, a truncated or corrupt file, or an unexpected file "
        f"encoding — not a row-level data quality issue."
    )
    fix = (
        "Re-export or re-transfer the source file and confirm it uses the expected "
        "pipe-delimited format before re-running this data source."
    )
    return explanation, fix


def _sla_risk(evidence: dict[str, Any]) -> tuple[str, str]:
    expected_by = evidence.get("expected_by")
    if evidence.get("status") == "missing":
        explanation = (
            f"The expected batch did not arrive at all for this run (expected by "
            f"{expected_by} per the configured daily schedule). A fully missing feed, as "
            f"opposed to a late one, typically indicates an upstream job failure, a broken "
            f"file transfer, or a scheduling/credentials issue on the source system."
        )
        fix = (
            "Check the upstream job/schedule that produces this feed for a failure, and "
            "confirm file-transfer credentials/connectivity; escalate to the source system "
            "owner if the feed remains missing after the next expected cycle."
        )
        return explanation, fix

    actual_time = evidence.get("actual_time")
    delay = evidence.get("elapsed_delay_minutes")
    explanation = (
        f"This batch was ingested at {actual_time}, {delay} minute(s) after the expected "
        f"arrival time of {expected_by}. Occasional lateness often traces back to an "
        f"upstream job running long or a delayed handoff; recurring lateness suggests the "
        f"SLA schedule itself may need to be renegotiated."
    )
    fix = (
        "Check the upstream job's recent run times for a trend; if this is a one-off "
        "delay, no action may be needed, but if it recurs, either fix the upstream "
        "schedule or update this data source's sla_schedule.expected_by to reflect a "
        "realistic SLA."
    )
    return explanation, fix


def _volume_anomaly(evidence: dict[str, Any]) -> tuple[str, str]:
    observed = evidence["observed_record_count"]
    mean = evidence["expected_mean"]
    stddev = evidence["expected_stddev"]
    direction = evidence["direction"]
    explanation = (
        f"This batch had {observed} records, a {direction} versus the historical baseline "
        f"of ~{mean:.0f} (±{stddev:.0f}). A volume {direction} like this typically "
        f"indicates an upstream extract filter changed, a partial file was delivered, or "
        f"(for a spike) a duplicate/backfill load was mistakenly included."
    )
    fix = (
        "Compare this batch's source query/extract window against the prior successful "
        "run; if the volume change is expected (e.g. a legitimate business event), no "
        "action is needed beyond confirming the new baseline going forward."
    )
    return explanation, fix


def _schema_drift(evidence: dict[str, Any]) -> tuple[str, str]:
    added = evidence.get("added_fields") or []
    removed = evidence.get("removed_fields") or []
    explanation = (
        f"This batch's structure differs from the last known-good structure: added "
        f"field(s) {added or 'none'}, removed field(s) {removed or 'none'}. Removed "
        f"fields often signal an upstream extract change or a broken column mapping; "
        f"added fields may be a legitimate schema evolution."
    )
    fix = (
        "If this is an intentional, expected schema change, update the data source's "
        "expected_schema to match and no further action is needed. If unintentional, "
        "investigate the upstream extract job for the change."
    )
    return explanation, fix


def _insufficient_baseline(evidence: dict[str, Any]) -> tuple[str, str]:
    current = evidence.get("current_run_count", 0)
    required = evidence.get("min_runs_required")
    explanation = (
        f"Volume and schema anomaly detection were skipped for this run because only "
        f"{current} prior run(s) are on record, below the {required} runs required to "
        f"establish a reliable baseline. This is expected for a new or recently reset "
        f"data source, not a data quality issue."
    )
    fix = (
        "No action needed — anomaly detection will activate automatically once enough "
        "successful runs have accumulated."
    )
    return explanation, fix


_RULE_TYPE_TEMPLATES: dict[RuleType, TemplateFn] = {
    RuleType.COMPLETENESS: _completeness,
    RuleType.VALIDITY: _validity,
    RuleType.UNIQUENESS: _uniqueness,
    RuleType.REFERENTIAL_INTEGRITY: _referential_integrity,
}

_KIND_TEMPLATES: dict[FindingKind, TemplateFn] = {
    FindingKind.REFERENCE_SET_STALE: _reference_set_stale,
    FindingKind.PARSE_FAILURE: _parse_failure,
    FindingKind.SLA_RISK: _sla_risk,
    FindingKind.VOLUME_ANOMALY: _volume_anomaly,
    FindingKind.SCHEMA_DRIFT: _schema_drift,
    FindingKind.INSUFFICIENT_BASELINE: _insufficient_baseline,
}


def explain(
    kind: FindingKind, evidence: dict[str, Any], rule: DataQualityRule | None
) -> tuple[str, str]:
    """Return (root_cause_explanation, recommended_fix) for a violation/anomaly.

    Always returns a non-empty pair — the deterministic guarantee behind SC-004,
    independent of any optional LLM enrichment.
    """
    if kind == FindingKind.RULE_VIOLATION and rule is not None and rule.type in _RULE_TYPE_TEMPLATES:
        return _RULE_TYPE_TEMPLATES[rule.type](evidence)
    if kind in _KIND_TEMPLATES:
        return _KIND_TEMPLATES[kind](evidence)
    # Generic fallback so explain() never returns empty strings, even for an
    # unanticipated kind/rule-type combination — keeps SC-004 unconditional.
    return (
        f"A '{kind.value}' condition was detected. Evidence: {evidence}.",
        "Review the evidence for this finding and investigate the underlying data source.",
    )
