"""Batch ingestion loader for pipe-delimited CMS-PUF-style files.

Distinguishes a batch that fails to parse entirely (Edge Case: corrupt file,
wrong delimiter) from one that parses but contains row-level defects — the
latter is left to the rule engine (src/rules/engine.py).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.models.data_source import DataSource
from src.models.finding import FindingKind
from src.rules.types import RuleViolation

DELIMITER = "|"


class BatchParseError(Exception):
    """Raised when a batch file cannot be parsed into a common frame at all."""

    def __init__(self, path: Path, reason: str):
        self.path = path
        self.reason = reason
        super().__init__(f"Failed to parse batch {path}: {reason}")


def parse_failure_violation(error: BatchParseError) -> RuleViolation:
    """Package a parse failure as a single RuleViolation (Edge Case: file fails to
    parse entirely) so the orchestrator can turn it into one clear Finding via the
    same explain layer used for row-level rule violations, rather than attempting
    row-level rules against an unparseable file.
    """
    return RuleViolation(
        kind=FindingKind.PARSE_FAILURE,
        rule=None,
        evidence={"path": str(error.path), "reason": error.reason},
    )


def load_batch(path: str | Path, data_source: DataSource) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        raise BatchParseError(path, "file does not exist")

    try:
        df = pd.read_csv(
            path,
            sep=DELIMITER,
            dtype=str,
            keep_default_na=False,
            engine="python",
        )
    except pd.errors.EmptyDataError as e:
        raise BatchParseError(path, "file is empty") from e
    except pd.errors.ParserError as e:
        raise BatchParseError(path, f"malformed file structure: {e}") from e
    except UnicodeDecodeError as e:
        raise BatchParseError(path, f"file is not valid text: {e}") from e

    _guard_against_wrong_delimiter(df, data_source, path)
    return df


def _guard_against_wrong_delimiter(df: pd.DataFrame, data_source: DataSource, path: Path) -> None:
    """A single-column result when multiple required fields are expected is a
    strong signal the file used the wrong delimiter (or is otherwise not the
    expected format), not a legitimate one-column dataset.
    """
    required_field_count = sum(1 for f in data_source.expected_schema if f.required)
    if required_field_count > 1 and df.shape[1] <= 1:
        raise BatchParseError(
            path,
            f"parsed to a single column but {required_field_count} required fields were "
            f"expected — likely wrong delimiter (expected '{DELIMITER}')",
        )
