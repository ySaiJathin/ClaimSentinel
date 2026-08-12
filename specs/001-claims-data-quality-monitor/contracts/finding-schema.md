# Contract: Finding Output Schema (JSON)

This is the record shape produced by the rule engine / anomaly detectors, persisted to SQLite, and consumed by the Streamlit dashboard. It is the contract between the "detection" side of the system and the "explain + present" side, and the shape a reviewer/test can assert against to verify FR-009/FR-010/FR-011/FR-013.

## Shape

```json
{
  "id": "6f1a...uuid",
  "pipeline_run_id": "b2e0...uuid",
  "data_source_id": "pharmacy",
  "kind": "rule_violation",
  "rule_id": "prod_srvc_id_valid",
  "severity": "warning",
  "summary": "142 records have an unrecognized NDC code (PROD_SRVC_ID)",
  "root_cause_explanation": "142 of 18,304 records (0.8%) have a PROD_SRVC_ID value not present in the current ndc_code_list reference set. This pattern (isolated invalid codes rather than a full-field failure) typically indicates the reference set is out of date rather than an upstream extraction failure.",
  "recommended_fix": "Refresh the ndc_code_list reference set from its source before re-running; if the count persists after refresh, quarantine the affected records for manual coding review rather than blocking the full batch.",
  "evidence": {
    "affected_record_count": 142,
    "total_record_count": 18304,
    "sample_record_ids": ["PDE-000123", "PDE-000456", "PDE-000789"],
    "sample_offending_values": ["00000-000-00", "99999-999-99"]
  },
  "explanation_source": "template",
  "created_at": "2026-08-12T14:02:11Z"
}
```

## Field contract

| Field | Required | Notes |
|---|---|---|
| `kind` | yes | One of `rule_violation`, `volume_anomaly`, `schema_drift`, `sla_risk`, `parse_failure`, `insufficient_baseline`, `reference_set_stale` |
| `rule_id` | conditionally | Present when `kind = rule_violation`; null otherwise |
| `severity` | yes | `info` \| `warning` \| `critical` — drives dashboard sort/filter (FR-011, FR-012) |
| `root_cause_explanation` | yes, non-empty | MUST never be empty or a generic placeholder — enforced before persistence (SC-004) |
| `recommended_fix` | yes, non-empty | Same guarantee as above |
| `evidence` | yes | Must contain enough detail to render a drill-down view without re-querying the raw batch file for simple cases (FR-013) |
| `explanation_source` | yes | `template` or `template+llm` — dashboard may badge LLM-enriched findings differently, but both satisfy the same required-fields contract |

## Consumer guarantees

- The dashboard filters on `data_source_id`, `kind`/finding type, and `severity` — these three fields are guaranteed present on every Finding regardless of `kind`.
- Grouping identical root causes (Edge Case: one upstream failure causing many row-level defects) is done by grouping Findings that share the same `rule_id` (or `kind`) + `pipeline_run_id`, presenting `evidence.affected_record_count` and a bounded `sample_record_ids` list rather than one Finding per row.
