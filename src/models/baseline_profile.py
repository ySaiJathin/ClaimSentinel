"""BaselineProfile model: a DataSource's historical statistical profile."""

from __future__ import annotations

from pydantic import BaseModel, Field

from src.models.data_source import SchemaField

DEFAULT_BASELINE_WINDOW_RUNS = 14
DEFAULT_MIN_RUNS_FOR_BASELINE = 3


class BaselineProfile(BaseModel):
    data_source_id: str
    volume_rolling_mean: float = 0.0
    volume_rolling_stddev: float = 0.0
    last_known_schema: list[SchemaField] = Field(default_factory=list)
    run_count: int = 0

    def has_sufficient_history(self, min_runs: int = DEFAULT_MIN_RUNS_FOR_BASELINE) -> bool:
        return self.run_count >= min_runs
