---

description: "Task list template for feature implementation"
---

# Tasks: Claims & Authorization Data Quality Anomaly Monitor

**Input**: Design documents from `/specs/001-claims-data-quality-monitor/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md (all present)

**Tests**: Included. `plan.md` specifies pytest with unit/integration/contract suites, and SC-002/SC-004 require verifying detection and explanation behavior against seeded fixtures — the quickstart.md scenarios are effectively the acceptance tests for each user story, so they are implemented as integration tests below.

**Organization**: Tasks are grouped by user story (from spec.md) to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)
- Paths are relative to the repository root and follow the single-project structure in `plan.md`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and basic structure

- [X] T001 Create project directory structure: `src/{models,ingestion,rules,anomaly,explain,persistence,cli,dashboard}/`, `config/{data_sources,reference}/`, `data/{raw,fixtures}/`, `tests/{unit,integration,contract}/` per plan.md Project Structure
- [X] T002 Initialize Python 3.11 project (`pyproject.toml`) with dependencies: pandas, pydantic, PyYAML, streamlit, SQLAlchemy, pytest; optional `anthropic` extra for LLM enrichment
- [X] T003 [P] Configure linting/formatting (ruff + black) and pytest configuration in `pyproject.toml`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core models, persistence, config loading, ingestion, and CLI scaffolding that every user story depends on

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T004 [P] Create `DataSource` pydantic model (id, display_name, domain, expected_schema with `always_blank`, sla_schedule, rule_set_ref, reference_sets) in `src/models/data_source.py` per data-model.md
- [X] T005 [P] Create `DataQualityRule` pydantic model (id, type, target_field, condition, severity, enabled) in `src/models/rule.py` per data-model.md
- [X] T006 [P] Create `Finding` pydantic model (id, pipeline_run_id, kind, rule_id, severity, summary, root_cause_explanation, recommended_fix, evidence, explanation_source) in `src/models/finding.py` per contracts/finding-schema.md
- [X] T007 [P] Create `PipelineRun` pydantic model (id, data_source_id, started_at/completed_at, batch_path, record_count, status, sla_status) in `src/models/pipeline_run.py` per data-model.md
- [X] T008 [P] Create `BaselineProfile` pydantic model (data_source_id, volume_rolling_mean/stddev, last_known_schema, run_count) in `src/models/baseline_profile.py` per data-model.md
- [X] T009 [P] Create `ReferenceSet` pydantic model (id, source_path, key_field, refreshed_at) in `src/models/reference_set.py` per data-model.md
- [X] T010 Implement SQLite schema and SQLAlchemy engine setup for `PipelineRun`, `Finding`, `BaselineProfile` tables in `src/persistence/db.py` (depends on T004-T009)
- [X] T011 Implement repository layer (save/query `PipelineRun`, `Finding`, `BaselineProfile`; run-history queries) in `src/persistence/repository.py` (depends on T010)
- [X] T012 [P] Implement rule-config YAML loader enforcing all 7 validation rules from contracts/rule-config-schema.md (required keys, target_field existence, unique rule ids, reference_set existence, valid severity, fail-fast rejection, `always_blank` field exclusion) in `src/rules/config_loader.py` (depends on T004, T005)
- [X] T013 [P] Contract test: valid config loads successfully and each of the 7 validation-rule violations is rejected with a specific field-level error, in `tests/contract/test_rule_config_schema.py` (depends on T012)
- [X] T014 [P] Implement batch ingestion loader for pipe-delimited CMS-PUF-style files into a common DataFrame, catching and classifying unparseable files, in `src/ingestion/loader.py` (depends on T004)
- [X] T015 Implement CLI skeleton with `monitor` command group and `monitor rules validate --source <id>` in `src/cli/main.py` (depends on T012)
- [X] T016 [P] Author `config/data_sources/claims.yaml` with real fields (`BENE_ID`, `CLM_ID`, `CLM_FROM_DT`, `ICD_DGNS_CD1`, `HCPCS_CD`, `PRVDR_NUM`, `CLM_PMT_AMT`, `always_blank` fields), sla_schedule, and base rule set per contracts/rule-config-schema.md
- [X] T017 [P] Author `config/data_sources/pharmacy.yaml` with real PDE fields (`BENE_ID`, `PDE_ID`, `SRVC_DT`, `PROD_SRVC_ID`, `QTY_DSPNSD_NUM`, `DAYS_SUPLY_NUM`, `TOT_RX_CST_AMT`), sla_schedule, and base rule set per data-model.md
- [X] T018 [P] Author `config/data_sources/prior_auth.yaml` with the fixture schema (`BENE_ID`, request id, service dates, diagnosis/procedure codes, `PRVDR_NUM`, `auth_status`), sla_schedule, and base rule set per data-model.md
- [X] T019 [P] Create `provider_crosswalk` reference set file `config/reference/provider_crosswalk.csv` keyed by `PRVDR_NUM`/`Prscrbr_NPI` per data-model.md ReferenceSet section
- [X] T020 [P] Create `ndc_code_list` reference set file `config/reference/ndc_code_list.csv` keyed by `PROD_SRVC_ID` per data-model.md ReferenceSet section
- [X] T021 [P] Create seeded fixture batch `data/fixtures/claims_seeded.csv` with: a row missing `BENE_ID`, a row with an invalid `ICD_DGNS_CD1`, two rows sharing the same `CLM_ID`, and a row with a `PRVDR_NUM` absent from `provider_crosswalk` (per quickstart.md Scenario 1)
- [X] T022 [P] Create seeded fixture batch `data/fixtures/pharmacy_seeded.csv` with a row containing an invalid/unrecognized `PROD_SRVC_ID` (per spec.md Acceptance Scenario 1.2)
- [X] T023 [P] Create seeded fixture batch `data/fixtures/prior_auth_seeded.csv` with a row referencing a `PRVDR_NUM` absent from `provider_crosswalk` (per spec.md Acceptance Scenario 1.3)

**Checkpoint**: Foundation ready — models, persistence, config validation, ingestion, and CLI scaffolding all exist. User story implementation can now begin.

---

## Phase 3: User Story 1 - Triage flagged data quality issues with an explanation and fix (Priority: P1) 🎯 MVP

**Goal**: Running the monitor against a seeded batch produces findings for every injected defect, each with a plain-language root cause and a recommended fix, visible and drillable in the dashboard.

**Independent Test**: Run the monitor against `data/fixtures/claims_seeded.csv` and confirm each seeded defect (missing field, invalid code, duplicate, broken reference) produces a Finding with a non-empty `root_cause_explanation` and `recommended_fix`.

### Tests for User Story 1

- [X] T024 [P] [US1] Contract test: every persisted `Finding` has non-empty `root_cause_explanation` and `recommended_fix`, and required fields (`kind`, `severity`, `data_source_id`) are always present, in `tests/contract/test_finding_schema.py`
- [X] T025 [P] [US1] Integration test: run the monitor against `data/fixtures/claims_seeded.csv` and assert findings of type `completeness`, `validity`, `uniqueness`, and `referential_integrity` are all produced with explanations and fixes (quickstart Scenario 1) in `tests/integration/test_pipeline_claims_quality.py`

### Implementation for User Story 1

- [X] T026 [P] [US1] Implement completeness check (missing/null required fields) in `src/rules/completeness.py`
- [X] T027 [P] [US1] Implement validity check (pattern/range/valid-value-list) in `src/rules/validity.py`
- [X] T028 [P] [US1] Implement uniqueness check (duplicate key detection) in `src/rules/uniqueness.py`
- [X] T029 [P] [US1] Implement referential integrity check against a `ReferenceSet`, including stale-reference detection producing a `reference_set_stale` finding kind, in `src/rules/referential_integrity.py`
- [X] T030 [US1] Implement rule engine orchestrator that runs all enabled `DataQualityRule`s for a batch and produces raw violation records in `src/rules/engine.py` (depends on T026-T029)
- [X] T031 [P] [US1] Implement root-cause explanation template library (one template per rule type, plus `parse_failure` and `reference_set_stale`) in `src/explain/templates.py`
- [X] T032 [US1] Implement the explain layer that converts a raw violation into a `Finding`, enforcing non-empty `root_cause_explanation`/`recommended_fix` before persistence (data-model.md Finding validation) in `src/explain/generate.py` (depends on T031, T006)
- [X] T033 [US1] Wire parse-failure handling (Edge Case: file fails to parse entirely) into a single `parse_failure` Finding and `status = failed_to_parse` short-circuit in `src/ingestion/loader.py` (depends on T014, T032)
- [X] T034 [US1] Implement `monitor run --source <id> [--batch <path>]` orchestrating ingest → rule engine → explain → persist → run summary in `src/cli/main.py` (depends on T030, T032, T011, T015)
- [X] T035 [US1] Implement Streamlit findings list view with filters on `data_source_id`, `kind`, `severity` in `src/dashboard/app.py` (depends on T011)
- [X] T036 [US1] Implement Streamlit drill-down detail panel per finding (evidence, root_cause_explanation, recommended_fix) in `src/dashboard/app.py` (depends on T035)

**Checkpoint**: User Story 1 is fully functional and independently testable — findings with explanations and fixes are detectable and viewable end-to-end.

---

## Phase 4: User Story 2 - Detect processing anomalies and SLA risk before downstream teams are impacted (Priority: P2)

**Goal**: Late/missing feeds, abnormal volume, and schema drift are each detected as a distinct, explained finding before rule-level checks even run.

**Independent Test**: Simulate a missed SLA window, a volume spike/drop against an established baseline, and a schema change; confirm each produces a distinct, correctly labeled finding.

### Tests for User Story 2

- [X] T037 [P] [US2] Integration test: an `sla_risk` Finding fires when the configured `sla_schedule.expected_by` has passed with no on-time batch (quickstart Scenario 2, part 1) in `tests/integration/test_pipeline_sla.py`
- [X] T038 [P] [US2] Integration test: after establishing a baseline over several runs, a `volume_anomaly` Finding fires on an outlier batch and a `schema_drift` Finding fires on a batch missing a previously-required column (quickstart Scenario 2, part 2) in `tests/integration/test_pipeline_anomaly.py`

### Implementation for User Story 2

- [X] T039 [P] [US2] Implement timeliness/SLA check comparing ingestion time against `sla_schedule.expected_by` in `src/rules/timeliness.py`
- [X] T040 [P] [US2] Implement volume-anomaly detector (rolling mean/stddev z-score against `BaselineProfile`, configurable threshold) in `src/anomaly/volume.py`
- [X] T041 [P] [US2] Implement schema-drift detector (structural diff of current batch vs `BaselineProfile.last_known_schema`) in `src/anomaly/schema_drift.py`
- [X] T042 [US2] Implement `BaselineProfile` update logic (rolling window, `min_runs_for_baseline` gating, `insufficient_baseline` Finding when below minimum) in `src/persistence/repository.py` (depends on T011, T040, T041)
- [X] T043 [US2] Extend the explanation template library with `timeliness`/`volume_anomaly`/`schema_drift`/`insufficient_baseline` templates in `src/explain/templates.py` (depends on T031)
- [X] T044 [US2] Wire timeliness and anomaly detection into `monitor run` orchestration, updating `PipelineRun.sla_status`/`status` accordingly in `src/cli/main.py` (depends on T034, T039, T040, T041, T042)
- [X] T045 [US2] Implement `monitor baseline reset --source <id> --confirm` command in `src/cli/main.py` (depends on T042)
- [X] T046 [US2] Implement Streamlit run-history view per data source (volume/SLA trend over prior runs) in `src/dashboard/app.py` (depends on T035)

**Checkpoint**: User Stories 1 and 2 both work independently — rule violations, SLA risk, and processing anomalies are all detected, explained, and visible.

---

## Phase 5: User Story 3 - Configure and tune quality rules and thresholds without engineering support (Priority: P3)

**Goal**: A data engineer/analyst can add or edit a rule, threshold, or SLA schedule in a source's YAML config and see it take effect on the very next run, with no code change.

**Independent Test**: Add a new validity rule to `config/data_sources/claims.yaml`, run the monitor against a batch that violates it, and confirm the new rule's findings appear without modifying any source code.

### Tests for User Story 3

- [X] T047 [P] [US3] Integration test: adding a new validity rule and tightening `anomaly_detection.volume_zscore_threshold` in a source's YAML config is picked up and enforced on the next `monitor run` with no code change (quickstart Scenario 3) in `tests/integration/test_pipeline_config_change.py`

### Implementation for User Story 3

- [X] T048 [US3] Ensure `monitor run` and `monitor rules validate` always re-read the rule config fresh from disk on each invocation (no in-process/cross-run caching) in `src/rules/config_loader.py` (depends on T012)
- [X] T049 [US3] Add inline documentation comments to `config/data_sources/*.yaml` explaining each rule type's `condition` shape so new rules/thresholds can be authored by following the pattern (depends on T016, T017, T018)

**Checkpoint**: All three user stories are independently functional — detection+explanation, anomaly/SLA monitoring, and no-code rule configuration all work end-to-end.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Improvements that span multiple user stories

- [X] T050 [P] Implement optional LLM narrative enrichment (`template+llm`) with graceful fallback to the template output on missing key/network failure in `src/explain/llm_enrichment.py`
- [X] T051 [P] Add unit tests for each rule-engine check (completeness, validity, uniqueness, referential_integrity, timeliness) in `tests/unit/test_rules.py`
- [X] T052 [P] Add unit tests for the volume and schema-drift anomaly detectors in `tests/unit/test_anomaly.py`
- [X] T053 [P] Add unit tests asserting the explanation template library never produces an empty explanation/fix for any defined finding kind in `tests/unit/test_explain.py`
- [X] T054 [P] Write project README with setup and run instructions referencing quickstart.md
- [X] T055 Run the full quickstart.md validation (all 4 scenarios) end-to-end and record results

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories
- **User Story 1 (Phase 3)**: Depends on Foundational only
- **User Story 2 (Phase 4)**: Depends on Foundational only; reuses `monitor run` scaffolding from US1 (T034) but is independently testable once that scaffold exists
- **User Story 3 (Phase 5)**: Depends on Foundational only (specifically the config loader, T012); does not require US1/US2 implementation to be testable in isolation, though a real end-to-end demo benefits from all three being present
- **Polish (Phase 6)**: Depends on the user stories it touches being complete

### Within Each User Story

- Tests are written before implementation and should fail first
- Rule/anomaly checks before the orchestrator that calls them
- Orchestrator before CLI wiring
- CLI wiring before dashboard views that read persisted results

### Parallel Opportunities

- All Setup tasks marked [P] can run in parallel
- T004-T009 (all six models) can run in parallel
- T016-T023 (config files, reference sets, fixtures) can all run in parallel once T004 (DataSource shape) is settled
- Within each user story, all rule/anomaly-check implementation tasks marked [P] can run in parallel before their orchestrator task
- Once Foundational is complete, US1, US2, and US3 can be staffed and developed in parallel (US2 and US3 both build on US1's `monitor run` scaffold, so in a single-developer sequence, complete US1 first)

---

## Parallel Example: User Story 1

```bash
# Launch tests for User Story 1 together:
Task: "Contract test for Finding schema in tests/contract/test_finding_schema.py"
Task: "Integration test for claims fixture quality run in tests/integration/test_pipeline_claims_quality.py"

# Launch the four rule-check implementations together:
Task: "Implement completeness check in src/rules/completeness.py"
Task: "Implement validity check in src/rules/validity.py"
Task: "Implement uniqueness check in src/rules/uniqueness.py"
Task: "Implement referential integrity check in src/rules/referential_integrity.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (CRITICAL — blocks all stories)
3. Complete Phase 3: User Story 1
4. **STOP and VALIDATE**: Run quickstart.md Scenario 1 against `data/fixtures/claims_seeded.csv`
5. Demo: a seeded batch produces explained, fixable findings in the dashboard — this alone demonstrates the core "bad data quietly breaks things" value proposition

### Incremental Delivery

1. Setup + Foundational → foundation ready
2. Add User Story 1 → validate via quickstart Scenario 1 → demo (MVP!)
3. Add User Story 2 → validate via quickstart Scenario 2 → demo (adds SLA/anomaly detection)
4. Add User Story 3 → validate via quickstart Scenario 3 → demo (proves the config-driven story)
5. Polish (Phase 6) → validate via quickstart Scenario 4 (edge cases) and the full quickstart run

---

## Notes

- [P] tasks touch different files with no unmet dependencies
- [Story] labels (US1/US2/US3) trace every story-phase task back to spec.md
- Every seeded-fixture defect maps directly to a spec.md Acceptance Scenario — keep that traceability when editing fixtures
- Commit after each task or logical group
- Stop at any checkpoint to validate a story independently before moving on
