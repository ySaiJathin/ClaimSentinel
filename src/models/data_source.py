"""DataSource model: a monitored claims, pharmacy, or prior-authorization feed."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class Domain(StrEnum):
    CLAIMS = "claims"
    PHARMACY = "pharmacy"
    PRIOR_AUTH = "prior_auth"


class FieldType(StrEnum):
    STRING = "string"
    DATE = "date"
    DECIMAL = "decimal"
    INTEGER = "integer"


class SchemaField(BaseModel):
    field_name: str
    type: FieldType
    required: bool = False
    # True when the source's own documentation states this field is always
    # blank/fixed-constant in this data release (e.g. CMS Synthetic Medicare
    # Claims PUF Section 6). Rules must never target such a field.
    always_blank: bool = False


class SlaSchedule(BaseModel):
    frequency: str
    expected_by: str  # "HH:MM" local time-of-day


class DataSource(BaseModel):
    id: str
    display_name: str
    domain: Domain
    expected_schema: list[SchemaField]
    sla_schedule: SlaSchedule
    rule_set_ref: str
    reference_sets: list[str] = Field(default_factory=list)

    @field_validator("expected_schema")
    @classmethod
    def at_least_one_required_field(cls, v: list[SchemaField]) -> list[SchemaField]:
        if not any(f.required for f in v):
            raise ValueError("expected_schema must list at least one required field")
        return v

    def field_names(self) -> set[str]:
        return {f.field_name for f in self.expected_schema}

    def always_blank_field_names(self) -> set[str]:
        return {f.field_name for f in self.expected_schema if f.always_blank}
