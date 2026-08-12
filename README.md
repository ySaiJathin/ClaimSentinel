# Claims & Authorization Data Quality Anomaly Monitor

A prototype that ingests batch claims, pharmacy, and prior-authorization data, runs a
configurable rule engine plus statistical anomaly detection against a historical
baseline, and turns every flagged issue into a plain-language root-cause explanation
with a recommended fix — surfaced through a filterable, drill-down dashboard.

See `specs/001-claims-data-quality-monitor/spec.md` for the full feature spec,
`plan.md` for the technical design, and `data-model.md` / `contracts/` for the data
shapes referenced below.

## Setup

Requires Python 3.11+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

The optional `anthropic` extra (`pip install -e ".[llm]"`) enables LLM-enriched
explanations when `ANTHROPIC_API_KEY` is set — this is purely additive; the monitor
produces complete, non-empty explanations and fixes with no LLM access at all.

## Running the monitor

```bash
# Validate a data source's rule config without running anything
monitor rules validate --source claims

# Evaluate a batch against a data source's rules, SLA, and anomaly baseline
monitor run --source claims --batch data/fixtures/claims_seeded.csv
monitor run --source pharmacy --batch data/fixtures/pharmacy_seeded.csv
monitor run --source prior_auth --batch data/fixtures/prior_auth_seeded.csv

# Reset a data source's rolling baseline (e.g. after an intentional schema/volume change)
monitor baseline reset --source claims --confirm
```

Exit codes: `0` for `ok`/`warnings`, `1` for `critical`/`failed_to_parse` (see
`specs/001-claims-data-quality-monitor/contracts/cli-contract.md`).

## Dashboard

```bash
streamlit run src/dashboard/app.py
```

Shows a filterable findings list (by data source, finding type, severity) with a
drill-down panel per finding (root cause, recommended fix, evidence), plus a
per-source run history view. Reads from the same SQLite store (`monitor.db` by
default; override with the `MONITOR_DB_PATH` environment variable) that `monitor
run` writes to.

## Monitored data sources

Configured under `config/data_sources/*.yaml`; each file documents its own rule
types and `condition` shapes inline. See `specs/001-claims-data-quality-monitor/
research.md` for how each domain maps to its underlying public dataset (or, for
`prior_auth`, why it's a fixture rather than a real public source).

- **claims** — CMS Synthetic Medicare Claims PUF outpatient claims
- **pharmacy** — CMS Synthetic Medicare Claims PUF Part D Event (PDE) file
- **prior_auth** — a fixture dataset structurally modeled on the claims shape

## Validating the prototype end-to-end

`specs/001-claims-data-quality-monitor/quickstart.md` walks through four scenarios
(rule violations with explanations, SLA/anomaly detection, config-driven rule
changes, and edge-case handling) that together prove the feature works as specified.

## Tests

```bash
python -m pytest
```
