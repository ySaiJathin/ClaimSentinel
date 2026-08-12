"""`monitor` CLI: rules validate | run | baseline reset (see contracts/cli-contract.md).

`baseline reset` is wired up here as a registered subcommand whose handler is
filled in by User Story 2 (T045).
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from src.anomaly import schema_drift as schema_drift_anomaly
from src.anomaly import volume as volume_anomaly
from src.explain.generate import to_finding
from src.explain.llm_enrichment import enrich
from src.ingestion.loader import BatchParseError, load_batch, parse_failure_violation
from src.models.baseline_profile import BaselineProfile
from src.models.finding import FindingKind
from src.models.pipeline_run import PipelineRun, RunStatus
from src.models.rule import Severity
from src.persistence import repository as repo
from src.persistence.db import DEFAULT_DB_PATH, get_engine, init_db
from src.rules.config_loader import DEFAULT_REFERENCE_DIR, load_rule_config, validate_rule_config
from src.rules.engine import run_rules
from src.rules.timeliness import evaluate_sla
from src.rules.types import RuleViolation

DEFAULT_CONFIG_DIR = Path("config/data_sources")
DEFAULT_BATCH_DIR = Path("data/raw")


def _config_path_for(source: str, config_dir: Path = DEFAULT_CONFIG_DIR) -> Path:
    return config_dir / f"{source}.yaml"


def cmd_rules_validate(args: argparse.Namespace) -> int:
    config_path = _config_path_for(args.source, Path(args.config_dir))
    if not config_path.exists():
        print(f"No rule config found for source '{args.source}' at {config_path}", file=sys.stderr)
        return 1

    is_valid, errors = validate_rule_config(config_path, reference_dir=Path(args.reference_dir))
    if not is_valid:
        print(f"Rule config for '{args.source}' is INVALID:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    loaded = load_rule_config(config_path, reference_dir=Path(args.reference_dir))
    by_type: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for rule in loaded.rules:
        by_type[rule.type.value] = by_type.get(rule.type.value, 0) + 1
        by_severity[rule.severity.value] = by_severity.get(rule.severity.value, 0) + 1
    print(f"Rule config for '{args.source}' is valid: {len(loaded.rules)} rule(s)")
    print(f"  by type: {by_type}")
    print(f"  by severity: {by_severity}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    config_path = _config_path_for(args.source, Path(args.config_dir))
    if not config_path.exists():
        print(f"No rule config found for source '{args.source}' at {config_path}", file=sys.stderr)
        return 1

    reference_dir = Path(args.reference_dir)
    is_valid, errors = validate_rule_config(config_path, reference_dir=reference_dir)
    if not is_valid:
        print(f"Rule config for '{args.source}' is INVALID — fix before running:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    loaded = load_rule_config(config_path, reference_dir=reference_dir)
    data_source = loaded.data_source

    batch_path = Path(args.batch) if args.batch else DEFAULT_BATCH_DIR / f"{args.source}.csv"

    engine = get_engine(args.db_path)
    init_db(engine)

    run = PipelineRun(data_source_id=args.source, batch_path=str(batch_path))
    ingestion_time = datetime.now()  # local time, matched against sla_schedule (research.md §7)

    # SLA "missing" is evaluated before attempting to read the file at all — a
    # nonexistent batch is an SLA risk, not a parse failure (those are file-present
    # but malformed).
    if not batch_path.exists():
        run.sla_status, sla_violation = evaluate_sla(data_source, ingestion_time, batch_found=False)
        run.status = RunStatus.CRITICAL
        run.completed_at = datetime.now(UTC)
        finding = to_finding(sla_violation, run.id, data_source.id)
        repo.save_pipeline_run(engine, run)
        repo.save_findings(engine, [finding])
        print(f"Run CRITICAL for '{args.source}': batch missing ({finding.summary})", file=sys.stderr)
        return 1

    try:
        df = load_batch(batch_path, data_source)
    except BatchParseError as e:
        run.status = RunStatus.FAILED_TO_PARSE
        run.completed_at = datetime.now(UTC)
        finding = to_finding(parse_failure_violation(e), run.id, data_source.id)
        repo.save_pipeline_run(engine, run)
        repo.save_findings(engine, [finding])
        print(f"Run FAILED_TO_PARSE for '{args.source}': {e.reason}", file=sys.stderr)
        return 1

    run.record_count = len(df)
    run.sla_status, sla_violation = evaluate_sla(data_source, ingestion_time, batch_found=True)

    violations: list[RuleViolation] = run_rules(df, data_source, loaded.rules, reference_dir)
    if sla_violation is not None:
        violations.append(sla_violation)

    prior_baseline = repo.get_baseline_profile(engine, args.source) or BaselineProfile(
        data_source_id=args.source
    )
    min_runs = loaded.anomaly_detection.min_runs_for_baseline
    if not prior_baseline.has_sufficient_history(min_runs):
        violations.append(
            RuleViolation(
                kind=FindingKind.INSUFFICIENT_BASELINE,
                evidence={
                    "current_run_count": prior_baseline.run_count,
                    "min_runs_required": min_runs,
                },
            )
        )
    else:
        volume_violation = volume_anomaly.check(
            run.record_count,
            prior_baseline,
            loaded.anomaly_detection.volume_zscore_threshold,
            min_runs,
        )
        if volume_violation is not None:
            violations.append(volume_violation)
        schema_violation = schema_drift_anomaly.check(df, prior_baseline)
        if schema_violation is not None:
            violations.append(schema_violation)

    findings_list = [enrich(to_finding(v, run.id, data_source.id)) for v in violations]

    severities = {f.severity for f in findings_list}
    if Severity.CRITICAL in severities:
        run.status = RunStatus.CRITICAL
    elif severities - {Severity.INFO}:
        run.status = RunStatus.WARNINGS
    else:
        run.status = RunStatus.OK
    run.completed_at = datetime.now(UTC)

    repo.save_pipeline_run(engine, run)
    repo.save_findings(engine, findings_list)
    repo.update_baseline_after_run(
        engine, args.source, list(df.columns), data_source.expected_schema,
        loaded.anomaly_detection.baseline_window_runs,
    )

    by_kind: dict[str, int] = {}
    for f in findings_list:
        by_kind[f.kind.value] = by_kind.get(f.kind.value, 0) + 1
    print(
        f"Run {run.status.value.upper()} for '{args.source}': {run.record_count} record(s), "
        f"sla={run.sla_status.value}, {len(findings_list)} finding(s)"
    )
    if by_kind:
        print(f"  findings by kind: {by_kind}")

    return 0 if run.status in (RunStatus.OK, RunStatus.WARNINGS) else 1


def cmd_baseline_reset(args: argparse.Namespace) -> int:
    if not args.confirm:
        print(
            f"Refusing to reset baseline for '{args.source}' without --confirm "
            "(this clears rolling volume/schema history).",
            file=sys.stderr,
        )
        return 1
    engine = get_engine(args.db_path)
    init_db(engine)
    repo.reset_baseline_profile(engine, args.source)
    print(f"Baseline for '{args.source}' has been reset; it will rebuild over the next runs.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="monitor", description="Claims & Authorization Data Quality Anomaly Monitor")
    subparsers = parser.add_subparsers(dest="command", required=True)

    rules_parser = subparsers.add_parser("rules", help="Rule config operations")
    rules_subparsers = rules_parser.add_subparsers(dest="rules_command", required=True)
    rules_validate_parser = rules_subparsers.add_parser("validate", help="Validate a data source's rule config")
    rules_validate_parser.add_argument("--source", required=True, help="DataSource id, e.g. 'claims'")
    rules_validate_parser.add_argument("--config-dir", default=str(DEFAULT_CONFIG_DIR))
    rules_validate_parser.add_argument("--reference-dir", default=str(DEFAULT_REFERENCE_DIR))
    rules_validate_parser.set_defaults(func=cmd_rules_validate)

    run_parser = subparsers.add_parser("run", help="Run the monitor for a data source")
    run_parser.add_argument("--source", required=True, help="DataSource id, e.g. 'claims'")
    run_parser.add_argument("--batch", default=None, help="Path to the batch file to evaluate")
    run_parser.add_argument("--config-dir", default=str(DEFAULT_CONFIG_DIR))
    run_parser.add_argument("--reference-dir", default=str(DEFAULT_REFERENCE_DIR))
    run_parser.add_argument("--db-path", default=DEFAULT_DB_PATH)
    run_parser.set_defaults(func=cmd_run)

    baseline_parser = subparsers.add_parser("baseline", help="Baseline operations")
    baseline_subparsers = baseline_parser.add_subparsers(dest="baseline_command", required=True)
    baseline_reset_parser = baseline_subparsers.add_parser("reset", help="Reset a data source's baseline")
    baseline_reset_parser.add_argument("--source", required=True)
    baseline_reset_parser.add_argument("--confirm", action="store_true")
    baseline_reset_parser.add_argument("--db-path", default=DEFAULT_DB_PATH)
    baseline_reset_parser.set_defaults(func=cmd_baseline_reset)

    return parser


def app(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except NotImplementedError as e:
        print(str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(app())
