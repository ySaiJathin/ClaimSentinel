# Phase 0 Research: Claims & Authorization Data Quality Anomaly Monitor

All items from Technical Context were resolvable with reasonable defaults for a prototype; this document records the decision, rationale, and alternatives considered for each non-trivial technology or approach choice so the reasoning is auditable during implementation and review.

## 1. Sample data sources

**Decision**: Use the three referenced public datasets as follows, corrected after directly fetching/searching each source (see citations below): the **CMS Synthetic Medicare Claims PUF** for both the "claims" domain (its inpatient/outpatient/carrier/SNF/HHA/hospice/DME claim files) and the "pharmacy" domain (its included Part D Event/PDE file) — all joined by a common `BENE_ID`; the **CMS Part D Prescribers by Provider and Drug** dataset as a supplementary pharmacy-side reference set (prescriber NPI ↔ drug name validity), not a primary feed, since it is an aggregate provider+drug rollup rather than per-claim transactions; and a **fixture-based "prior_auth" domain**, structurally modeled on the claims/PDE shape with an added authorization-status field, since the **Healthcare.gov Exchange PUFs turn out to be plan/benefit-design reference files, not prior-authorization transaction data** — this is a correction from the original plan.

**Verification performed**: Fetched the official CMS Synthetic Medicare Claims PUFs User Guide (May 2023) directly — [data.cms.gov/collection/synthetic-medicare-enrollment-fee-for-service-claims-and-prescription-drug-event](https://data.cms.gov/collection/synthetic-medicare-enrollment-fee-for-service-claims-and-prescription-drug-event), user guide PDF at `data.cms.gov/sites/default/files/2023-05/.../User Guide - CMS Synthetic RIF Files May 2023_AM508_v2.pdf`. `data.cms.gov` and `data.healthcare.gov` themselves are JS-rendered single-page apps that return only a page title to an automated fetch — their dataset/dictionary pages could not be read directly. For the Part D Prescribers dataset, field names were corroborated via search results referencing [data.cms.gov's data dictionary](https://data.cms.gov/resources/medicare-part-d-prescribers-by-provider-and-drug-data-dictionary) and [catalog.data.gov](https://catalog.data.gov/dataset/medicare-part-d-prescribers-by-provider-and-drug), not a direct dictionary fetch (the dictionary page is also JS-rendered). For Healthcare.gov, the Exchange PUF file list (Business Rules PUF, Plan Attributes PUF, Benefits and Cost Sharing PUF, Rate PUF, Service Area PUF, etc.) was confirmed via search referencing [cms.gov/marketplace/resources/data/public-use-files](https://www.cms.gov/marketplace/resources/data/public-use-files) (direct fetch 403'd) and [data.healthcare.gov/qhp-landscape-files](https://data.healthcare.gov/qhp-landscape-files); no field-level confirmation of a prior-authorization indicator was found, consistent with these being plan-design rather than transactional files. CCW's FFS-claims and PDE codebook PDFs (referenced by the CMS user guide as the source of the synthetic data's field names) were unreachable (`www2.ccwdata.org` connection refused) — the claim-type field names used in `data-model.md` beyond what the User Guide itself lists are therefore the standard, widely-published CMS RIF/CCW field names (e.g. `CLM_ID`, `CLM_FROM_DT`, `ICD_DGNS_CD1`, `HCPCS_CD`, `CLM_PMT_AMT`), not independently re-verified against the codebook PDF in this session.

**Rationale**: All three are public, free, require no PHI handling or BAA, and are explicitly named in the feature input. Using real (if synthetic/aggregate) government data gives the rule engine realistic column names, code systems (NDC, HCPCS/CPT-like), and messiness to detect, which is more convincing for a prototype than fully synthetic fixtures alone. Correcting the prior-auth domain to a fixture rather than mis-citing the Healthcare.gov PUFs preserves the credibility of the "real data" framing for the two domains that do have a real public source.

**Alternatives considered**: Purely synthetic/generated data (faker-style) for all three domains — rejected as primary source for claims/pharmacy because it wouldn't demonstrate real-world schema/code-set quirks; treating the Healthcare.gov PUF as a literal prior-auth source (the original plan) — rejected after verification because it would misrepresent what that dataset contains; a live payer data feed — rejected as out of scope/unavailable and would introduce PHI concerns.

**Key structural facts from the verified CMS Synthetic Medicare Claims PUF user guide** (directly relevant to `data-model.md`):
- Files are `|`-pipe-delimited, one header row, one row per record; 19 files total: `beneficiary_2015.csv` … `beneficiary_2023.csv` (yearly snapshots), `carrier.csv`, `dme.csv`, `hha.csv`, `hospice.csv`, `inpatient.csv`, `outpatient.csv`, `pde.csv`, `snf.csv`.
- Every file carries a `BENE_ID` column — the join key across all files for a given synthetic beneficiary; this is the natural referential-integrity anchor (a claim/PDE record's `BENE_ID` must exist in the beneficiary file).
- Field names/semantics are drawn from three official CCW codebooks: the Medicare Beneficiary Summary File (MBSF) codebook, the Medicare FFS Claims codebook, and the Medicare Part D Event (PDE)/Drug Characteristics codebook — the RIF format requires ICD-10-CM, HCPCS, and NDC code systems.
- **Important data-quality caveat baked into the source itself**: not every RIF field is modeled with realistic values — the user guide's Section 6 enumerates, per claim type, fields that are always blank or a fixed constant (e.g. every `*_PHYSN_UPIN` field, `FI_NUM`, `FI_CLM_PROC_DT`, `NCH_BENE_BLOOD_DDCTBL_LBLTY_AM`, `CLM_PPS_CPTL_*_AMT` fields, and more — dozens per file). A completeness/validity rule naively pointed at one of these would fire as a false positive on every single run, which directly informed the `data-model.md` and rule-config guidance to explicitly exclude known-fixed/blank fields from active DQ rules.
- Also caveated in the source: Synthea (the generator) only exports clinical events that have a mappable billable code; "non-mappable" activity is silently dropped from the export. This is a known, documented limitation of the source data rather than a pipeline defect — worth keeping in mind if the monitor is ever pointed at a raw (non-CMS-exported) Synthea output instead of the published RIF-format PUF.

## 2. Rule engine design

**Decision**: Build a small, purpose-built rule engine configured via YAML (one file per data source under `config/data_sources/`), with rule *types* (completeness, validity, uniqueness, referential_integrity, timeliness) implemented as composable Python check functions that read their parameters from config. Rule semantics are modeled after Great Expectations "Expectations" (declarative, one assertion per rule) and Soda "checks" (YAML-defined, human-readable) as referenced in the feature input.

**Rationale**: Depending on the actual `great_expectations` or `soda-core` libraries would pull in heavy dependencies (data context setup, checkpoints, cloud integrations) that add setup friction disproportionate to a prototype's scope, and both are explicitly flagged in the input as "reference only." A lightweight custom engine keeps FR-014 (config-driven rules, no code changes) simple to satisfy and keeps the run fast enough to meet the <30s performance goal.

**Alternatives considered**: Adopt `great_expectations` directly — rejected for setup weight and slower iteration; adopt `soda-core` directly — rejected for the same reason plus less mature Python-native ergonomics for custom referential-integrity checks against a local reference set.

## 3. Anomaly detection (volume drift & schema drift)

**Decision**: Volume anomalies use a simple z-score against the rolling mean/standard deviation of prior run volumes stored in the `BaselineProfile` (flag if |z| exceeds a configurable threshold, default 2.5). Schema drift is a direct structural diff (field added / removed / type changed) between the current batch's inferred schema and the last known-good schema snapshot.

**Rationale**: With only a handful of historical runs available in a prototype (no multi-year production history), a full ML/time-series anomaly model would be overfit and unexplainable. Z-score and structural diff are both simple to compute, fast, and — critically — easy to explain in a finding's root-cause text ("volume was 3.1 std-dev below the 14-run rolling average"), which directly serves FR-009/SC-001.

**Alternatives considered**: Seasonal/ML forecasting (e.g., Prophet, isolation forest) — rejected as overkill and harder to explain in plain language for a prototype with limited run history; static min/max thresholds only — rejected as less adaptive than a rolling baseline and doesn't satisfy FR-015 (baseline built from run history).

## 4. Root-cause explanation & recommended fix generation

**Decision**: A deterministic template library (one template per rule/anomaly type, parameterized with the specific field, values, and stats involved) is the primary and *always-available* explanation mechanism — this alone satisfies FR-009/FR-010/SC-004 with zero external dependency. When an LLM API key is configured, an optional enrichment pass sends the structured finding (rule type, field, stats, template explanation) to rewrite it into a more natural, context-aware narrative, but the structured template output remains the fallback if the call fails or no key is present.

**Rationale**: The feature explicitly frames this as "a strong pairing of data engineering and AI," but FR-009/FR-010 and SC-004 require every finding to have an explanation and fix — that must not be allowed to fail/degrade if a network call fails. A template-first, LLM-enrichment-second design satisfies both the reliability requirement and the "AI pairing" framing.

**Alternatives considered**: LLM-only generation (no template fallback) — rejected because it would violate the offline-capable constraint and put SC-004 at risk of nondeterministic failure; fully manual/static text with no parameterization — rejected as too generic to name the actual affected field/values, undermining SC-001's "no additional investigation needed" bar.

## 5. Dashboard / report surface

**Decision**: Streamlit app reading directly from the SQLite store populated by the CLI/pipeline run, with a findings table (filterable by data source, finding type, severity) and a drill-down detail view per finding (FR-012, FR-013).

**Rationale**: Streamlit gives a working interactive, filterable dashboard with drill-down in very little code, appropriate for a single-user local prototype, and avoids building a separate frontend/backend/API layer.

**Alternatives considered**: Static HTML report (e.g., Jinja-rendered) — rejected because it can't support live filtering/drill-down without extra JS; full web app (Flask/FastAPI + React) — rejected as disproportionate engineering effort for a prototype with no multi-user requirement.

## 6. Persistence

**Decision**: SQLite (via SQLAlchemy) for `PipelineRun`, `Finding`, and `BaselineProfile` records; sample batch files and reference sets remain as flat files on disk (not loaded into the DB), referenced by path from the run record.

**Rationale**: Zero external service dependency, trivially portable, sufficient for prototype scale (single environment, modest run history), and satisfies FR-015 (retain run history to compare against prior runs).

**Alternatives considered**: A managed/external database — rejected as unnecessary operational overhead for a local prototype; storing everything in flat JSON files — rejected because comparing current vs. historical baselines is materially easier with simple SQL queries.

## 7. Simulating timeliness/SLA against static downloaded files

**Decision**: Since the reference datasets are static downloads (no live arrival timestamps), the prototype treats each configured data source's *ingestion event* (when `monitor run` processes that file) as the "arrival" for SLA purposes, evaluated against a configurable expected-arrival schedule in that source's YAML config. This is documented as a known simplification, not a hidden behavior.

**Rationale**: This is the only viable way to demonstrate FR-006/SC-003 (SLA-risk detection) without a live production pipeline, while keeping the mechanism transparent and testable (a test can simply run `monitor run` outside/inside the configured window and assert the SLA finding fires accordingly).

**Alternatives considered**: Fabricating fake arrival timestamps embedded in fixture metadata — rejected as more indirect and harder for a reviewer to verify than simply using real ingestion time against a configured schedule.

## Outcome

All Technical Context items are resolved; no `NEEDS CLARIFICATION` markers remain.
