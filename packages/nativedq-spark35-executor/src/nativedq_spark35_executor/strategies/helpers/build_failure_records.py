
from enum import Enum
from types import UnionType
from typing import Callable, List, Union, get_args, get_origin, get_type_hints

from nativedq.definitions.dq_test import DQTest
from nativedq.execution import DQFailureRecord, FailureKind
from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import (
    ArrayType,
    DataType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)


# Preserve the public Spark output column names.
_FAILURE_COLUMN_NAMES = {
    "test_index": "_dq_test_index",
    "test_name": "_dq_test_name",
    "test_version": "_dq_test_version",
    "failure_kind": "_dq_failure_kind",
    "rule_id": "_dq_rule_id",
    "location": "_dq_rule_location",
    "severity": "_dq_severity",
    "dimension": "_dq_dimension",
    "description": "_dq_description",
}

FAILURE_COLUMNS = list(_FAILURE_COLUMN_NAMES.values())


def _spark_type(annotation: type) -> DataType:
    """Convert supported Python annotations into Spark types."""

    origin = get_origin(annotation)

    if origin in (Union, UnionType):
        args = [arg for arg in get_args(annotation) if arg is not type(None)]

        if len(args) != 1:
            raise TypeError(f"Unsupported union annotation: {annotation}")

        return _spark_type(args[0])

    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return StringType()

    mapping = {
        int: IntegerType(),
        str: StringType(),
    }

    try:
        return mapping[annotation]
    except KeyError:
        raise TypeError(
            f"Unsupported annotation for Spark schema: {annotation}"
        ) from None


def _failure_schema() -> StructType:
    """Derive the Spark struct schema from DQFailureRecord."""

    annotations = get_type_hints(DQFailureRecord)

    return StructType(
        [
            StructField(
                name=name,
                dataType=_spark_type(annotation),
                nullable=type(None) in get_args(annotation),
            )
            for name, annotation in annotations.items()
        ]
    )


_FAILURE_STRUCT = _failure_schema()


def build_failure_records(
    result_df: DataFrame,
    source_columns: List[str],
    exprs: List[Column],
    tests: List[DQTest],
    is_failed: Callable[[int], Column],
) -> DataFrame:
    """Return one row per failed (source row, test) pair.

    result_df must already contain the failure bitmap.
    is_failed maps a test index to the native expression
    that reads its corresponding bit.
    """

    if len(tests) != len(exprs):
        raise ValueError(
            f"Expected one expression per test, "
            f"got {len(tests)} tests and {len(exprs)} expressions."
        )

    if not tests:
        failure_array = F.array().cast(ArrayType(_FAILURE_STRUCT))
    else:
        failure_array = F.array_compact(
            F.array(
                *[
                    _failure_struct(
                        index,
                        test,
                        expr,
                        is_failed(index),
                    )
                    for index, (test, expr) in enumerate(zip(tests, exprs))
                ]
            )
        )

    exploded = result_df.select(
        *source_columns,
        F.explode(failure_array).alias("_dq_failure"),
    )

    return exploded.select(
        *source_columns,
        *[
            F.col(f"_dq_failure.{field}").alias(output_name)
            for field, output_name in _FAILURE_COLUMN_NAMES.items()
        ],
    )


def _failure_struct(
    index: int,
    test: DQTest,
    expr: Column,
    failed: Column,
) -> Column:
    """Build a native Spark failure struct."""

    failure_kind = F.when(
        expr.isNull(),
        F.lit(FailureKind.NULL_RESULT.value),
    ).otherwise(
        F.lit(FailureKind.PREDICATE_FALSE.value)
    )

    values = {
        "test_index": F.lit(index),
        "test_name": _string(test.name),
        "test_version": _string(test.version),
        "failure_kind": failure_kind,
        "rule_id": _string(_rule_id(test)),
        "location": _string(_rule_location(test)),
        "severity": _string(_rule_severity(test)),
        "dimension": _string(_rule_dimension(test)),
        "description": _string(_description(test)),
    }

    return F.when(
        failed,
        F.struct(
            *[
                values[name].alias(name)
                for name in DQFailureRecord.model_fields
            ]
        ),
    )


def _string(value: object | None) -> Column:
    return F.lit(value).cast("string")


def _rule_id(test: DQTest) -> str | None:
    return getattr(test, "contract_rule_id", None)


def _rule_location(test: DQTest) -> str | None:
    return getattr(test, "location", None)


def _rule_severity(test: DQTest) -> str | None:
    return getattr(test, "severity", None)


def _rule_dimension(test: DQTest) -> str | None:
    return getattr(test, "dimension", None)


def _description(test: DQTest) -> str | None:
    return (
        getattr(test, "contract_rule_description", None)
        or test.description
    )
