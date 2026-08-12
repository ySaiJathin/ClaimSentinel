"""Streamlit dashboard: findings list with filters and per-finding drill-down.

Satisfies FR-012 (filterable dashboard/report view) and FR-013 (drill-down to
the evidence behind a finding). Reads directly from the same SQLite store the
CLI/pipeline writes to (see plan.md Structure Decision) — no separate API layer.

Run with: streamlit run src/dashboard/app.py
"""

from __future__ import annotations

import os

import streamlit as st

from src.persistence import repository as repo
from src.persistence.db import DEFAULT_DB_PATH, get_engine, init_db

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}
SEVERITY_BADGE = {"critical": "\U0001f534", "warning": "\U0001f7e1", "info": "\U0001f535"}

st.set_page_config(page_title="Claims & Authorization Data Quality Monitor", layout="wide")
st.title("Claims & Authorization Data Quality Anomaly Monitor")

db_path = os.environ.get("MONITOR_DB_PATH", DEFAULT_DB_PATH)
engine = get_engine(db_path)
init_db(engine)

all_findings = repo.list_findings(engine)
all_runs = repo.list_pipeline_runs(engine)

if not all_findings and not all_runs:
    st.info("No runs yet. Run `monitor run --source <id> --batch <path>` to evaluate a batch.")
    st.stop()

if all_findings:
    data_sources = sorted({f.data_source_id for f in all_findings})
    kinds = sorted({f.kind.value for f in all_findings})
    severities = sorted(
        {f.severity.value for f in all_findings}, key=lambda s: SEVERITY_ORDER.get(s, 9)
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        selected_sources = st.multiselect("Data source", data_sources, default=data_sources)
    with col2:
        selected_kinds = st.multiselect("Finding type", kinds, default=kinds)
    with col3:
        selected_severities = st.multiselect("Severity", severities, default=severities)

    filtered = [
        f
        for f in all_findings
        if f.data_source_id in selected_sources
        and f.kind.value in selected_kinds
        and f.severity.value in selected_severities
    ]
    filtered.sort(key=lambda f: (SEVERITY_ORDER.get(f.severity.value, 9), f.created_at))

    st.subheader(f"Findings ({len(filtered)})")

    if not filtered:
        st.warning("No findings match the selected filters.")

    for f in filtered:
        badge = SEVERITY_BADGE.get(f.severity.value, "⚪")
        header = f"{badge} [{f.severity.value.upper()}] {f.data_source_id} — {f.summary}"
        with st.expander(header):
            meta = f"**Kind:** `{f.kind.value}`"
            if f.rule_id:
                meta += f"  **Rule:** `{f.rule_id}`"
            st.markdown(meta)
            st.markdown(f"**Root cause:** {f.root_cause_explanation}")
            st.markdown(f"**Recommended fix:** {f.recommended_fix}")
            st.markdown(f"**Explanation source:** `{f.explanation_source.value}`")
            st.markdown("**Evidence:**")
            st.json(f.evidence)
            st.caption(f"Pipeline run: {f.pipeline_run_id} · {f.created_at.isoformat()}")
else:
    st.info("No findings recorded yet, but run history exists below.")

st.divider()
st.subheader("Run history")

runs_by_source: dict[str, list] = {}
for r in all_runs:
    runs_by_source.setdefault(r.data_source_id, []).append(r)

STATUS_BADGE = {
    "ok": "\U0001f7e2",
    "warnings": "\U0001f7e1",
    "critical": "\U0001f534",
    "failed_to_parse": "⚫",
}

for source_id in sorted(runs_by_source):
    runs = runs_by_source[source_id]  # already most-recent-first (repository query order)
    with st.expander(f"Runs for '{source_id}' ({len(runs)})"):
        for r in runs:
            badge = STATUS_BADGE.get(r.status.value, "⚪")
            st.markdown(
                f"{badge} `{r.started_at.isoformat(timespec='seconds')}` — "
                f"status **{r.status.value}**, sla **{r.sla_status.value}**, "
                f"{r.record_count} record(s) · `{r.batch_path}`"
            )
