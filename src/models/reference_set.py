"""ReferenceSet model: a supporting dataset used for referential-integrity/validity checks."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

DEFAULT_STALENESS_WINDOW_DAYS = 30


class ReferenceSet(BaseModel):
    id: str
    source_path: str
    key_field: str
    refreshed_at: datetime

    def is_stale(
        self, as_of: datetime, staleness_window_days: int = DEFAULT_STALENESS_WINDOW_DAYS
    ) -> bool:
        age = as_of - self.refreshed_at
        return age.days > staleness_window_days
