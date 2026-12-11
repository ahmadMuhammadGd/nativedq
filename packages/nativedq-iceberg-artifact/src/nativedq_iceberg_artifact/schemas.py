"""Iceberg schemas and table properties for persisted artifacts."""

from datetime import datetime
from enum import Enum
from types import UnionType
from typing import Annotated, Union, get_args, get_origin
from uuid import UUID

from nativedq.execution.dq_artifacts import (
    DQExecutionResultRecord,
    DQTestVersionRecord,
)
from pydantic import AwareDatetime, BaseModel
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.transforms import DayTransform
from pyiceberg.types import (
    BooleanType,
    DoubleType,
    ListType,
    LongType,
    NestedField,
    StringType,
    TimestamptzType,
    UUIDType,
)

FORMAT_VERSION = 2
TARGET_FILE_SIZE_BYTES = 134217728

TABLE_PROPERTIES = {
    "format-version": str(FORMAT_VERSION),
    "write.target-file-size-bytes": str(TARGET_FILE_SIZE_BYTES),
}

EXECUTED_AT_FIELD_ID = 8


def _unwrap_optional(annotation):
    """Return the underlying type and whether None is allowed."""

    origin = get_origin(annotation)

    if origin in (Union, UnionType):
        args = get_args(annotation)
        non_none = [arg for arg in args if arg is not type(None)]

        if len(non_none) == 1:
            return non_none[0], len(non_none) != len(args)

        raise TypeError(f"Unsupported union: {annotation}")

    return annotation, False


def _unwrap_annotated(annotation):
    if get_origin(annotation) is Annotated:
        return get_args(annotation)[0]

    return annotation


def _iceberg_type(annotation, element_id=None):
    """Translate a Python annotation into an Iceberg type."""

    annotation = _unwrap_annotated(annotation)
    annotation, _nullable = _unwrap_optional(annotation)

    origin = get_origin(annotation)

    if origin is list:
        if element_id is None:
            raise ValueError("List fields require an explicit element ID.")

        element_type, element_nullable = _unwrap_optional(
            get_args(annotation)[0]
        )

        return ListType(
            element_id=element_id,
            element_type=_iceberg_type(element_type),
            element_required=not element_nullable,
        )

    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return StringType()

    if annotation is AwareDatetime or (
        isinstance(annotation, type) and issubclass(annotation, datetime)
    ):
        return TimestamptzType()

    mapping = {
        str: StringType,
        int: LongType,
        float: DoubleType,
        bool: BooleanType,
        UUID: UUIDType,
    }

    try:
        return mapping[annotation]()
    except KeyError:
        raise TypeError(f"Unsupported Python type: {annotation}") from None


def pydantic_to_iceberg(
    model: type[BaseModel],
    field_ids: dict[str, int],
    element_ids: dict[str, int] | None = None,
) -> Schema:
    """Translate a Pydantic model into an Iceberg schema.

    Field IDs are explicitly managed by the artifact adapter.
    """

    element_ids = element_ids or {}

    missing = set(model.model_fields) - set(field_ids)

    if missing:
        raise ValueError(f"Missing Iceberg field IDs: {sorted(missing)}")

    ids = list(field_ids.values())

    if len(ids) != len(set(ids)):
        raise ValueError("Iceberg field IDs must be unique.")

    fields = []

    for name, model_field in model.model_fields.items():
        annotation, nullable = _unwrap_optional(
            _unwrap_annotated(model_field.annotation)
        )

        fields.append(
            NestedField(
                field_id=field_ids[name],
                name=name,
                field_type=_iceberg_type(
                    annotation,
                    element_id=element_ids.get(name),
                ),
                required=not nullable,
            )
        )

    return Schema(*fields)


TEST_VERSIONS_SCHEMA = pydantic_to_iceberg(
    DQTestVersionRecord,
    field_ids={
        "test_version": 1,
        "test_name": 2,
        "description": 3,
        "target_engine": 4,
        "implementation": 5,
        "parameters": 6,
        "configuration": 7,
        "registered_at": 8,
    },
)

EXECUTION_RESULTS_SCHEMA = pydantic_to_iceberg(
    DQExecutionResultRecord,
    field_ids={
        "execution_uuid": 1,
        "dataset_id": 2,
        "dataset_name": 3,
        "test_version": 4,
        "test_name": 5,
        "tested_columns": 6,
        "target_engine": 7,
        "executed_at": EXECUTED_AT_FIELD_ID,
        "status": 9,
        "failed_percentage": 10,
        "failed_rows": 11,
        "evaluated_rows": 12,
        "metadata": 13,
        # Dataset identity
        "database": 14,
        "namespace": 15,
        "schema_name": 16,
        "table_name": 17,
        "physical_path": 18,
    },
    element_ids={
        "tested_columns": 100,
    },
)

EXECUTION_RESULTS_PARTITION_SPEC = PartitionSpec(
    PartitionField(
        source_id=EXECUTED_AT_FIELD_ID,
        field_id=1000,
        transform=DayTransform(),
        name="executed_at_day",
    )
)
