"""Rule-config YAML loader enforcing the contract in contracts/rule-config-schema.md.

A config file that fails validation is rejected as a whole with specific,
field-level error messages (validation rule 6) — never partially applied.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from src.models.data_source import DataSource
from src.models.rule import DataQualityRule

DEFAULT_REFERENCE_DIR = Path("config/reference")
REQUIRED_TOP_LEVEL_KEYS = ("id", "domain", "expected_schema", "sla_schedule", "rules")


class AnomalyDetectionConfig(BaseModel):
    volume_zscore_threshold: float = 2.5
    baseline_window_runs: int = 14
    min_runs_for_baseline: int = 3


class RuleConfigValidationError(Exception):
    """Raised when a rule config file fails one or more validation rules.

    Carries every violation found (not just the first) so a user can fix
    the file in one pass rather than a slow error-fix-rerun loop.
    """

    def __init__(self, source_path: Path, errors: list[str]):
        self.source_path = source_path
        self.errors = errors
        message = f"Rule config {source_path} failed validation:\n" + "\n".join(
            f"  - {e}" for e in errors
        )
        super().__init__(message)


class LoadedRuleConfig(BaseModel):
    data_source: DataSource
    rules: list[DataQualityRule]
    anomaly_detection: AnomalyDetectionConfig


def load_rule_config(
    path: str | Path, reference_dir: str | Path = DEFAULT_REFERENCE_DIR
) -> LoadedRuleConfig:
    path = Path(path)
    reference_dir = Path(reference_dir)
    errors: list[str] = []

    raw = _read_yaml(path)

    for key in REQUIRED_TOP_LEVEL_KEYS:
        if key not in raw:
            errors.append(f"missing required top-level key '{key}'")
    if errors:
        # Can't safely proceed to model construction without the required keys.
        raise RuleConfigValidationError(path, errors)

    data_source, ds_errors = _build_data_source(raw, path)
    errors.extend(ds_errors)

    raw_rules = raw.get("rules") or []
    rules, rule_errors = _build_rules(raw_rules)
    errors.extend(rule_errors)

    anomaly_detection, anomaly_errors = _build_anomaly_detection(raw.get("anomaly_detection"))
    errors.extend(anomaly_errors)

    if data_source is not None and rules:
        errors.extend(_validate_rule_targets(data_source, rules))
        errors.extend(_validate_unique_rule_ids(rules))
        errors.extend(_validate_referential_integrity_rules(data_source, rules, reference_dir))

    if errors:
        raise RuleConfigValidationError(path, errors)

    assert data_source is not None
    assert anomaly_detection is not None
    return LoadedRuleConfig(data_source=data_source, rules=rules, anomaly_detection=anomaly_detection)


def validate_rule_config(
    path: str | Path, reference_dir: str | Path = DEFAULT_REFERENCE_DIR
) -> tuple[bool, list[str]]:
    """CLI-friendly wrapper: returns (is_valid, errors) instead of raising."""
    try:
        load_rule_config(path, reference_dir)
        return True, []
    except RuleConfigValidationError as e:
        return False, e.errors


def _read_yaml(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise RuleConfigValidationError(path, ["file does not contain a YAML mapping at top level"])
    return data


def _build_data_source(raw: dict[str, Any], path: Path) -> tuple[DataSource | None, list[str]]:
    # DataSource requires rule_set_ref; the config file IS the rule set, so default it
    # to the file's own path when the author didn't set it explicitly.
    ds_fields = {k: v for k, v in raw.items() if k != "rules" and k != "anomaly_detection"}
    ds_fields.setdefault("rule_set_ref", str(path))
    try:
        return DataSource.model_validate(ds_fields), []
    except ValidationError as e:
        return None, [f"data source: {_format_pydantic_error(err)}" for err in e.errors()]


def _build_rules(raw_rules: list[Any]) -> tuple[list[DataQualityRule], list[str]]:
    rules: list[DataQualityRule] = []
    errors: list[str] = []
    for i, raw_rule in enumerate(raw_rules):
        try:
            rules.append(DataQualityRule.model_validate(raw_rule))
        except ValidationError as e:
            rule_id = raw_rule.get("id", f"<index {i}>") if isinstance(raw_rule, dict) else f"<index {i}>"
            for err in e.errors():
                errors.append(f"rule '{rule_id}': {_format_pydantic_error(err)}")
    return rules, errors


def _build_anomaly_detection(raw: Any) -> tuple[AnomalyDetectionConfig | None, list[str]]:
    try:
        return AnomalyDetectionConfig.model_validate(raw or {}), []
    except ValidationError as e:
        return None, [f"anomaly_detection: {_format_pydantic_error(err)}" for err in e.errors()]


def _validate_rule_targets(data_source: DataSource, rules: list[DataQualityRule]) -> list[str]:
    errors: list[str] = []
    known_fields = data_source.field_names()
    always_blank = data_source.always_blank_field_names()
    for rule in rules:
        if rule.target_field is None:
            continue
        if rule.target_field not in known_fields:
            errors.append(
                f"rule '{rule.id}': target_field '{rule.target_field}' is not in expected_schema"
            )
        elif rule.target_field in always_blank:
            errors.append(
                f"rule '{rule.id}': target_field '{rule.target_field}' is marked always_blank "
                "and must not be targeted by a rule (it is documented as never populated in "
                "this data source, so a rule against it would always produce a false positive)"
            )
    return errors


def _validate_unique_rule_ids(rules: list[DataQualityRule]) -> list[str]:
    seen: set[str] = set()
    errors: list[str] = []
    for rule in rules:
        if rule.id in seen:
            errors.append(f"rule id '{rule.id}' is not unique within this file")
        seen.add(rule.id)
    return errors


def _validate_referential_integrity_rules(
    data_source: DataSource, rules: list[DataQualityRule], reference_dir: Path
) -> list[str]:
    errors: list[str] = []
    for rule in rules:
        if rule.type != "referential_integrity":
            continue
        reference_set_id = rule.condition.get("reference_set")
        if not reference_set_id:
            errors.append(
                f"rule '{rule.id}': referential_integrity rule missing condition.reference_set"
            )
            continue
        if reference_set_id not in data_source.reference_sets:
            errors.append(
                f"rule '{rule.id}': condition.reference_set '{reference_set_id}' is not declared "
                "in this data source's reference_sets"
            )
        candidates = list(reference_dir.glob(f"{reference_set_id}.*"))
        if not candidates:
            errors.append(
                f"rule '{rule.id}': reference set '{reference_set_id}' has no matching file under "
                f"{reference_dir}/"
            )
    return errors


def _format_pydantic_error(err: dict[str, Any]) -> str:
    loc = ".".join(str(p) for p in err["loc"]) or "<root>"
    return f"{loc}: {err['msg']}"
