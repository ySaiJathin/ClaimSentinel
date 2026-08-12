# Contract: Data Source Rule Config (YAML)

One file per `DataSource`, at `config/data_sources/<id>.yaml`. This is the interface a data engineer or analyst edits to satisfy FR-014 (configure rules/thresholds without code changes) — it is the primary "user-facing contract" of the prototype alongside the CLI and the dashboard.

## Shape

Field names below (`BENE_ID`, `CLM_ID`, `CLM_FROM_DT`, `ICD_DGNS_CD1`, `HCPCS_CD`, `PRVDR_NUM`, `CLM_PMT_AMT`) are the real CMS Synthetic Medicare Claims PUF / CCW RIF field names, verified against the source's own user guide (`research.md` §1) rather than invented placeholders. `always_blank: true` marks fields the source itself documents as fixed/constant in this release — rule config load MUST reject any rule that targets one of these (see Validation rule 7 below).

```yaml
id: claims                       # DataSource.id — required, unique
display_name: "Institutional Claims (Outpatient)"
domain: claims                   # one of: claims | pharmacy | prior_auth

expected_schema:
  - field_name: BENE_ID
    type: string
    required: true
  - field_name: CLM_ID
    type: string
    required: true
  - field_name: CLM_FROM_DT
    type: date
    required: true
  - field_name: ICD_DGNS_CD1
    type: string
    required: true
  - field_name: HCPCS_CD
    type: string
    required: false
  - field_name: PRVDR_NUM
    type: string
    required: true
  - field_name: CLM_PMT_AMT
    type: decimal
    required: false
  - field_name: FI_NUM              # documented as always [Blank] in the source user guide
    type: string
    required: false
    always_blank: true

sla_schedule:
  frequency: daily
  expected_by: "06:00"           # local time-of-day the file must have been ingested by

reference_sets:
  - provider_crosswalk

rules:
  - id: bene_id_required
    type: completeness
    target_field: BENE_ID
    severity: critical

  - id: diagnosis_code_valid
    type: validity
    target_field: ICD_DGNS_CD1
    condition:
      # ICD-10-CM shape as stored in CMS RIF claims files — no decimal point
      # (e.g. "E1140", not "E11.40").
      pattern: "^[A-TV-Z][0-9][0-9AB][0-9A-Z]{0,4}$"
    severity: warning

  - id: no_duplicate_claims
    type: uniqueness
    condition:
      key_fields: [CLM_ID]
    severity: critical

  - id: provider_must_exist
    type: referential_integrity
    target_field: PRVDR_NUM
    condition:
      reference_set: provider_crosswalk
      reference_key: PRVDR_NUM
    severity: critical
    enabled: true

anomaly_detection:
  volume_zscore_threshold: 2.5     # default 2.5; higher = less sensitive
  baseline_window_runs: 14         # rolling window size
  min_runs_for_baseline: 3         # below this, findings are suppressed (see BaselineProfile.run_count)
```

## Validation rules (enforced on load, before any run)

1. `id`, `domain`, `expected_schema`, `sla_schedule`, `rules` are required top-level keys.
2. Every `rules[].target_field` (when present) must exist in `expected_schema[].field_name`.
3. Every `rules[].id` is unique within the file.
4. Every `referential_integrity` rule's `condition.reference_set` must appear in `reference_sets`, and that id must have a matching entry under `config/reference/`.
5. `severity` must be one of `info`, `warning`, `critical`.
6. A config file that fails validation is rejected with a specific, field-level error message (which validation rule failed and where) — it MUST NOT be silently partially applied. This is exposed via `monitor rules validate` (see cli-contract.md).
7. No `rules[].target_field` may reference an `expected_schema` field with `always_blank: true`. This rule exists because the CMS Synthetic Medicare Claims PUF's own documentation lists specific fields per claim type that are never populated in this data release by design — a completeness/validity rule against one of them would be a guaranteed false positive on every run (see `research.md` §1 and `data-model.md`).

## Compatibility

Adding a new rule, changing a `severity`, or updating `sla_schedule`/`anomaly_detection` thresholds are all additive/in-place edits to this file — no code change or redeploy is required, and the next `monitor run` for that source picks up the change (User Story 3, SC-005).
