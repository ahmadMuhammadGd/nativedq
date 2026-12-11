from datetime import datetime
from typing import Any, Dict, List

from nativedq.definitions.dq_dataset import DQDataset
from nativedq.execution import DQExecutionResult, DQTestResult


def make_dataset(
    *,
    name: str = "dataset",
    physical_path: str | None = "s3://bucket/data",
    **identity: Any,
) -> DQDataset:
    return DQDataset(name=name, physical_path=physical_path, **identity)


def make_result(
    test_results: List[DQTestResult],
    *,
    metadata: Dict[str, Any] | None = None,
    execution_uuid: str | None = None,
    result_df: Any = None,
    failures_df: Any = None,
    generated_at: datetime | None = None,
) -> DQExecutionResult:
    kwargs: Dict[str, Any] = {
        "test_results": test_results,
        "result_df": result_df,
        "failures_df": failures_df,
        "metadata": metadata or {},
    }

    if execution_uuid is not None:
        kwargs["uuid"] = execution_uuid
    if generated_at is not None:
        kwargs["generated_at"] = generated_at

    return DQExecutionResult(**kwargs)


def make_test_result(
    test,
    *,
    status: str = "PASS",
    failed_percentage: float = 0.0,
    failed_rows: int | None = 0,
    evaluated_rows: int | None = 10,
) -> DQTestResult:
    return DQTestResult(
        test=test,
        status=status,
        failed_percentage=failed_percentage,
        failed_rows=failed_rows,
        evaluated_rows=evaluated_rows,
    )
