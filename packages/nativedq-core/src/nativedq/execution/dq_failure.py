"""Engine-independent failure records for failed row/test pairs."""

from enum import Enum

from pydantic import BaseModel


class FailureKind(str, Enum):
    """Why a test expression marked a row as failed."""

    NULL_RESULT = "NULL_RESULT"
    PREDICATE_FALSE = "PREDICATE_FALSE"


class DQFailureRecord(BaseModel):
    """The non-row attributes of one failed (source row, test) pair.

    Row values are not stored here; an engine-native failure frame carries
    them alongside these attributes.
    """

    test_index: int
    test_name: str
    test_version: str
    failure_kind: FailureKind
    rule_id: str | None = None
    location: str | None = None
    severity: str | None = None
    dimension: str | None = None
    description: str | None = None
