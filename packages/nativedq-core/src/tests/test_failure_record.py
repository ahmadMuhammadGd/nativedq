import pytest
from nativedq.execution import DQExecutionResult, DQFailureRecord, FailureKind
from pydantic import ValidationError


def test_failure_kinds_serialize_as_stable_strings():
    assert FailureKind.NULL_RESULT.value == "NULL_RESULT"
    assert FailureKind.PREDICATE_FALSE.value == "PREDICATE_FALSE"


def test_record_serializes_required_and_optional_attributes():
    record = DQFailureRecord(
        test_index=2,
        test_name="not_null",
        test_version="abc123",
        failure_kind=FailureKind.NULL_RESULT,
        rule_id="customer_email_not_null",
        location="schema[0].quality[0]",
        severity="error",
        dimension="completeness",
        description="Every customer needs an email address.",
    )

    assert record.model_dump(mode="json") == {
        "test_index": 2,
        "test_name": "not_null",
        "test_version": "abc123",
        "failure_kind": "NULL_RESULT",
        "rule_id": "customer_email_not_null",
        "location": "schema[0].quality[0]",
        "severity": "error",
        "dimension": "completeness",
        "description": "Every customer needs an email address.",
    }


def test_record_optional_attributes_default_to_none():
    record = DQFailureRecord(
        test_index=0,
        test_name="positive",
        test_version="abc123",
        failure_kind=FailureKind.PREDICATE_FALSE,
    )

    assert record.rule_id is None
    assert record.location is None
    assert record.severity is None
    assert record.dimension is None
    assert record.description is None


@pytest.mark.parametrize(
    "missing",
    ["test_index", "test_name", "test_version", "failure_kind"],
)
def test_record_requires_identity_attributes(missing):
    values = {
        "test_index": 0,
        "test_name": "positive",
        "test_version": "abc123",
        "failure_kind": FailureKind.PREDICATE_FALSE,
    }
    del values[missing]

    with pytest.raises(ValidationError):
        DQFailureRecord(**values)


def test_execution_result_failures_df_defaults_to_none():
    result = DQExecutionResult(test_results=[], result_df="frame")

    assert result.failures_df is None


def test_execution_result_preserves_a_supplied_failures_df():
    failures = object()

    result = DQExecutionResult(
        test_results=[],
        result_df="frame",
        failures_df=failures,
    )

    assert result.failures_df is failures
