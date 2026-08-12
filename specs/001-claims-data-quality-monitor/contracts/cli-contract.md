# Contract: CLI Commands

The CLI is how a run is triggered and how rule config is validated; the dashboard is read-only against the same store.

## `monitor rules validate --source <id>`

Validates a `DataSource`'s YAML config against the rule-config-schema contract (see `rule-config-schema.md`) without running the pipeline.

- **Exit 0**: config valid — prints a summary of rule counts by type/severity.
- **Exit 1**: config invalid — prints every violated validation rule with the offending file/field, does not run.

## `monitor run --source <id> [--batch <path>]`

Executes one `PipelineRun` for the given `DataSource`:

1. Loads and validates rule config (fails fast per above if invalid).
2. Loads the batch (`--batch` path, or the source's configured default location).
3. Records SLA status by comparing ingestion time to `sla_schedule`.
4. Runs all enabled `DataQualityRule`s, producing `rule_violation` Findings.
5. Runs volume/schema anomaly detection against `BaselineProfile`, producing `volume_anomaly`/`schema_drift`/`insufficient_baseline` Findings.
6. Generates `root_cause_explanation` + `recommended_fix` for every Finding (template, +LLM if configured).
7. Persists the `PipelineRun`, all `Finding`s, and updates the `BaselineProfile`.
8. Prints a run summary (counts by severity, overall `status`) to stdout; full detail is in the dashboard.

**Exit codes**: `0` if `status` is `ok` or `warnings`; `1` if `status` is `critical` or `failed_to_parse` — so the command is usable as a pass/fail gate in a scripted context, even though this prototype doesn't wire it into a real scheduler.

## `monitor baseline reset --source <id>`

Clears the `BaselineProfile` for a source (e.g., after a known, intentional schema/volume change) so subsequent runs rebuild the baseline rather than flagging the new normal as anomalous. Requires `--confirm` to execute.

## `streamlit run app.py`

Launches the dashboard (separate from the CLI contract above, but sharing the same SQLite store): findings list with filters (`data_source_id`, `kind`, `severity`), a drill-down detail panel per Finding (rendering `evidence`, `root_cause_explanation`, `recommended_fix`), and a run-history view per data source (FR-012, FR-013).
