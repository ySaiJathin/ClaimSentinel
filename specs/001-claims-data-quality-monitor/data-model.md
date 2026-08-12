# Phase 1 Data Model: Claims & Authorization Data Quality Anomaly Monitor

Entities derived from the feature spec's Key Entities section, expanded with fields and relationships needed to support the functional requirements.

## DataSource

Represents one monitored feed (claims, pharmacy, or prior-authorization) and its configuration.

| Field | Type | Notes |
|---|---|---|
| `id` | string (slug) | Stable identifier, e.g. `claims`, `pharmacy`, `prior_auth` |
| `display_name` | string | Human-readable name shown in dashboard |
| `domain` | enum(`claims`, `pharmacy`, `prior_auth`) | Maps to FR-001 domain coverage |
| `expected_schema` | list of `{field_name, type, required, always_blank}` | Known-good schema; basis for schema-drift detection (FR-008) and completeness rules (FR-002). `always_blank` flags fields the source itself documents as fixed/constant/never-populated (see below) so rule authoring tools can warn against targeting them |
| `sla_schedule` | `{frequency, expected_by}` | e.g. daily, expected by 06:00 local; basis for FR-006 |
| `rule_set_ref` | path to rule config file | Points to the YAML file defining this source's rules (FR-014) |
| `reference_sets` | list of `ReferenceSet` ids | Reference data this source's rules depend on |

**Validation**: `id` unique across sources; `expected_schema` must list at least one `required` field; `sla_schedule.expected_by` must be a valid time-of-day/frequency expression; **no `DataQualityRule` may target a field where `always_blank = true`** (enforced at rule-config load time — see `contracts/rule-config-schema.md`) since such a rule would always fire and produce a false-positive finding.

**Grounding in real source data**: for the `claims` and `pharmacy` domains, `expected_schema` is populated from the CMS Synthetic Medicare Claims PUF's documented RIF-derived fields (verified against the source's own May 2023 user guide — see `research.md` §1), keyed by a shared `BENE_ID` across all files. Representative fields:

| Domain | File | Example real fields (verified or standard CCW/RIF names) |
|---|---|---|
| `claims` | `inpatient.csv` / `outpatient.csv` / `carrier.csv` / `snf.csv` / `hha.csv` / `hospice.csv` / `dme.csv` | `BENE_ID`, `CLM_ID`, `CLM_FROM_DT`, `CLM_THRU_DT`, `PRVDR_NUM` (institutional) or `PRF_PHYSN_NPI`/attending NPI (professional), `ICD_DGNS_CD1`…`ICD_DGNS_CDn`, `HCPCS_CD`, `CLM_PMT_AMT` |
| `pharmacy` | `pde.csv` | `BENE_ID`, `PDE_ID`, `SRVC_DT`, `PROD_SRVC_ID` (NDC code), `QTY_DSPNSD_NUM`, `DAYS_SUPLY_NUM`, `TOT_RX_CST_AMT` |
| `pharmacy` (reference) | CMS Part D Prescribers by Provider and Drug | `Prscrbr_NPI`, `Brnd_Name`, `Gnrc_Name`, `Tot_Clms`, `Tot_Day_Suply`, `Tot_Drug_Cst` — used as a `ReferenceSet` for prescriber/drug-name validity, not as the primary `pharmacy` feed |

Per-claim-type fields that the CMS user guide itself documents as always blank or a fixed constant (e.g. every `*_PHYSN_UPIN` field, `FI_NUM`, `FI_CLM_PROC_DT`, `NCH_BENE_BLOOD_DDCTBL_LBLTY_AM`, the `CLM_PPS_CPTL_*_AMT` group) MUST be loaded with `always_blank: true` and excluded from completeness/validity rule targeting — this is a documented characteristic of the source, not a defect, and treating it as one would make every run report the same noise (see `research.md` §1 and spec.md Assumptions).

The `prior_auth` domain has no equivalent real public source among the three referenced (the Healthcare.gov Exchange PUFs are plan/benefit-design reference files, not transaction records — see `research.md` §1 correction) and instead uses a fixture `expected_schema` structurally modeled on the claims shape above (`BENE_ID`, a claim/request identifier, service dates, diagnosis/procedure codes, `PRVDR_NUM`) plus an added `auth_status` field (e.g. `approved`/`denied`/`pending`) representative of a real authorization transaction.

## PipelineRun

One ingestion/evaluation event for a `DataSource`.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `data_source_id` | FK → DataSource | |
| `started_at` / `completed_at` | timestamp | |
| `batch_path` | string | Path to the evaluated file/extract |
| `record_count` | int | Row count of the batch |
| `status` | enum(`ok`, `warnings`, `critical`, `failed_to_parse`) | Overall outcome, derived from worst finding severity present |
| `sla_status` | enum(`on_time`, `late`, `missing`) | Result of the timeliness check (FR-006) |

**Relationships**: One `PipelineRun` has many `Finding`s. `PipelineRun`s for a given `DataSource`, ordered by time, feed the `BaselineProfile` (FR-015).

**State transitions**: `started_at` set on run start → `status`/`sla_status` set on completion. A run that fails to parse the batch entirely short-circuits to `status = failed_to_parse` with a single Finding describing the parse failure (per spec Edge Cases) rather than attempting rule evaluation.

## DataQualityRule

A configurable check definition, loaded from a `DataSource`'s rule config file.

| Field | Type | Notes |
|---|---|---|
| `id` | string (slug, unique within source) | e.g. `member_id_required` |
| `type` | enum(`completeness`, `validity`, `uniqueness`, `referential_integrity`, `timeliness`) | FR-002–FR-006 |
| `target_field` | string (nullable for timeliness/dataset-level rules) | |
| `condition` | type-specific parameters (e.g. valid-value list/regex/range for `validity`; key fields for `uniqueness`; reference set + key mapping for `referential_integrity`) | |
| `severity` | enum(`info`, `warning`, `critical`) | FR-011 |
| `enabled` | bool | Allows disabling a rule without deleting it |

**Validation**: `id` unique within a source's rule set; `target_field` (when present) must exist in the source's `expected_schema`; `referential_integrity` rules must reference a declared `ReferenceSet`.

## Finding

An instance of a rule violation or detected anomaly.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `pipeline_run_id` | FK → PipelineRun | |
| `kind` | enum(`rule_violation`, `volume_anomaly`, `schema_drift`, `sla_risk`, `parse_failure`) | Distinguishes rule-engine findings (FR-002–FR-006) from anomaly-detector findings (FR-007–FR-008) |
| `rule_id` | FK → DataQualityRule, nullable | Null for anomaly/SLA/parse findings not tied to a single configured rule |
| `severity` | enum(`info`, `warning`, `critical`) | FR-011 |
| `summary` | string | One-line description |
| `root_cause_explanation` | text | FR-009 — always populated, template-derived at minimum |
| `recommended_fix` | text | FR-010 — always populated |
| `evidence` | JSON | Affected record IDs/row indices, offending values, or stats (e.g. observed vs. expected volume) — supports drill-down (FR-013) |
| `explanation_source` | enum(`template`, `template+llm`) | Records whether LLM enrichment was applied, for transparency |

**Validation**: `root_cause_explanation` and `recommended_fix` MUST be non-empty at creation time (enforced in the explain layer before a Finding is persisted) — this is the data-layer guarantee behind SC-004.

## BaselineProfile

A `DataSource`'s historical statistical profile, updated after each successful run.

| Field | Type | Notes |
|---|---|---|
| `data_source_id` | FK → DataSource (1:1) | |
| `volume_rolling_mean` | float | Over last N runs (default N=14) |
| `volume_rolling_stddev` | float | |
| `last_known_schema` | same shape as `DataSource.expected_schema` snapshot | Used for drift diff (FR-008) |
| `run_count` | int | Number of runs contributing to the baseline; when `run_count` is below a minimum (default 3), volume/schema findings are suppressed and replaced with an `insufficient_baseline` informational Finding (FR-016, Edge Case: first run) |

## ReferenceSet

A supporting dataset used for referential-integrity/validity checks.

| Field | Type | Notes |
|---|---|---|
| `id` | string (slug) | e.g. `provider_crosswalk`, `ndc_code_list`, `prescriber_drug_xref` |
| `source_path` | string | Location of the reference file |
| `key_field` | string | Field used for lookup (e.g. `PRVDR_NUM`, `PROD_SRVC_ID`, `Prscrbr_NPI`) |
| `refreshed_at` | timestamp | Last time this reference set was loaded/updated — a stale `refreshed_at` (beyond a configurable staleness window) triggers a `reference_set_stale` Finding rather than silently treating every lookup as a referential-integrity break (Edge Case: stale reference data) |

Concretely: `provider_crosswalk` is keyed by `BENE_ID`-adjacent provider identifiers (`PRVDR_NUM` for institutional claims, prescriber `Prscrbr_NPI` for pharmacy) drawn from the CMS Synthetic Claims PUF's own claim files plus the CMS Part D Prescribers by Provider and Drug dataset; `ndc_code_list` is keyed by `PROD_SRVC_ID` (NDC) values observed in `pde.csv`, standing in for a real drug code reference table. Both are grounded in the verified source structure in `research.md` §1 rather than invented field names.

## Entity relationships

```text
DataSource 1───* PipelineRun 1───* Finding *───0..1 DataQualityRule
DataSource 1───1 BaselineProfile
DataSource *───* ReferenceSet   (via rule_set's referential_integrity rules)
```
