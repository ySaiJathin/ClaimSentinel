# Implementation Plan: Claims & Authorization Data Quality Anomaly Monitor

**Branch**: `001-claims-data-quality-monitor` | **Date**: 2026-08-12 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-claims-data-quality-monitor/spec.md`

## Summary

Build a prototype monitor that ingests batch claims, pharmacy (PDE-style), and prior-authorization sample data, runs a configurable rule engine (completeness, validity, uniqueness, referential integrity, timeliness/SLA) plus statistical anomaly detection (volume drift, schema drift) against a historical baseline, and turns every flagged issue into a human-readable root-cause explanation with a recommended fix. Results are persisted per run and surfaced through a filterable, drill-down dashboard. The rule engine is config-driven (YAML) so thresholds/schedules/new checks can be added without code changes, directly serving User Story 3 and satisfying SC-005.

## Technical Context

**Language/Version**: Python 3.11

**Primary Dependencies**: pandas (profiling & rule evaluation), pydantic (rule/config schema validation), PyYAML (rule config files), Streamlit (dashboard/report UI), SQLAlchemy + SQLite (run history & baseline persistence), Anthropic Python SDK (optional — narrative enrichment of root-cause explanations when an API key is configured)

**Storage**: SQLite file (`monitor.db`) for pipeline runs, findings, and baseline profiles; sample source data and reference sets (provider crosswalk, NDC code list) as flat files (CSV/Parquet) under a local `data/` directory

**Testing**: pytest (unit tests for rule engine, anomaly detectors, explanation templates; integration tests running the full pipeline against seeded fixture batches with known defects)

**Target Platform**: Local/single-user prototype — runs as a CLI (`monitor run --source claims`) plus a Streamlit web app (`streamlit run app.py`) on a developer machine; no deployment/hosting requirement for this phase

**Project Type**: Single project (data pipeline + local dashboard app)

**Performance Goals**: A single monitoring run (rule evaluation + anomaly detection) over a batch of up to 100k records completes in under 30 seconds on a standard laptop; dashboard filter/drill-down interactions respond in under 1 second

**Constraints**: No real member PHI — sample/synthetic public datasets only (CMS Synthetic Medicare Claims, CMS Part D Prescribers/PDE-style data, Healthcare.gov PUF files); root-cause explanations MUST be generated even with no network/LLM access (deterministic template fallback is mandatory, LLM enrichment is additive only); rules/thresholds/schedules MUST be editable via config files, not code, per FR-014

**Scale/Scope**: Three monitored data domains (claims, pharmacy, prior-authorization) backed by the three referenced public dataset sources; single-tenant, single-environment prototype; historical baseline built from repeated local runs (no multi-year production history assumed)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

The project constitution (`.specify/memory/constitution.md`) is still the unpopulated template — no project-specific principles, sections, or governance rules have been ratified for this repository. There are therefore no concrete gates to evaluate against. This plan instead defaults to general engineering discipline (simplicity, testability, no speculative abstraction) as stated in the global agent instructions. No violations to justify; **Complexity Tracking** is not needed.

*Post-Phase-1 re-check*: Unchanged — constitution still unpopulated. No new gates introduced by the Phase 1 design (data model, contracts, quickstart all stay within the single-project structure below; no additional services, repositories, or cross-cutting infrastructure were introduced).

## Project Structure

### Documentation (this feature)

```text
specs/001-claims-data-quality-monitor/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
│   ├── rule-config-schema.md
│   ├── finding-schema.md
│   └── cli-contract.md
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
src/
├── models/           # Pydantic models: DataSource, PipelineRun, Rule, Finding, BaselineProfile, ReferenceSet
├── ingestion/         # Loaders for claims / pharmacy / prior-auth sample datasets into a common frame
├── rules/             # Rule engine: completeness, validity, uniqueness, referential integrity, timeliness checks
├── anomaly/           # Volume-drift and schema-drift detectors against BaselineProfile
├── explain/           # Root-cause template library + optional LLM narrative enrichment
├── persistence/       # SQLite repository layer (runs, findings, baselines)
├── cli/               # `monitor run`, `monitor rules validate`, `monitor baseline reset` commands
└── dashboard/         # Streamlit app: findings list, filters, drill-down, run history

config/
├── data_sources/      # One YAML file per data source: schema, SLA schedule, rule set
└── reference/         # Provider crosswalk, NDC/code list locations

data/
├── raw/               # Downloaded sample batches (claims, pharmacy, prior-auth)
└── fixtures/          # Small seeded batches with known injected defects, for tests & demo

tests/
├── unit/              # Rule engine, anomaly detectors, explanation templates
├── integration/        # Full pipeline run against fixtures, asserting findings + explanations
└── contract/           # Rule-config schema validation, Finding output schema validation
```

**Structure Decision**: Single project. The feature is one cohesive local application (ingestion → rule engine → anomaly detection → explanation → persistence → dashboard) with no separate frontend/backend split — Streamlit reads directly from the same SQLite store the CLI/pipeline writes to, so a client/server API boundary isn't needed for this prototype.

## Complexity Tracking

*No constitution gates were violated (see Constitution Check above); this section is not applicable.*
