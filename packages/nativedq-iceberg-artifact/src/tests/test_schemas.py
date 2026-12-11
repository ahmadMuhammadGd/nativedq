from artifact_helpers import make_result, make_test_result
from nativedq import dq_test
from nativedq_iceberg_artifact.schemas import (
    EXECUTION_RESULTS_SCHEMA,
    FORMAT_VERSION,
    TARGET_FILE_SIZE_BYTES,
    TEST_VERSIONS_SCHEMA,
)
from nativedq_iceberg_artifact.store import IcebergArtifactStore
from pyiceberg.transforms import DayTransform
from pyiceberg.types import (
    DoubleType,
    ListType,
    LongType,
    StringType,
    TimestamptzType,
    UUIDType,
)


@dq_test
def schema_test(column: str):
    """Schema test definition."""
    return column


def store_one(config, dataset) -> None:
    result = make_result([make_test_result(schema_test)])
    IcebergArtifactStore(config).store(dataset, result)


def field_types(schema) -> dict:
    return {field.name: field.field_type for field in schema.fields}


def test_test_versions_schema_columns():
    types = field_types(TEST_VERSIONS_SCHEMA)

    assert list(types) == [
        "test_version",
        "test_name",
        "description",
        "target_engine",
        "implementation",
        "parameters",
        "configuration",
        "registered_at",
    ]
    assert isinstance(types["test_version"], StringType)
    assert isinstance(types["registered_at"], TimestamptzType)
    assert TEST_VERSIONS_SCHEMA.find_field("test_version").required is True


def test_execution_results_schema_columns():
    types = field_types(EXECUTION_RESULTS_SCHEMA)

    assert list(types) == [
        "execution_uuid",
        "database",
        "namespace",
        "schema_name",
        "table_name",
        "physical_path",
        "dataset_id",
        "dataset_name",
        "test_version",
        "test_name",
        "tested_columns",
        "target_engine",
        "executed_at",
        "status",
        "failed_percentage",
        "failed_rows",
        "evaluated_rows",
        "metadata",
    ]
    assert isinstance(types["execution_uuid"], UUIDType)
    assert isinstance(types["tested_columns"], ListType)
    assert isinstance(types["tested_columns"].element_field.field_type, StringType)
    assert isinstance(types["executed_at"], TimestamptzType)
    assert isinstance(types["failed_percentage"], DoubleType)
    assert isinstance(types["failed_rows"], LongType)
    assert isinstance(types["evaluated_rows"], LongType)
    assert EXECUTION_RESULTS_SCHEMA.find_field("execution_uuid").required is True
    assert EXECUTION_RESULTS_SCHEMA.find_field("dataset_id").required is True
    assert EXECUTION_RESULTS_SCHEMA.find_field("executed_at").required is True


def test_created_tables_use_format_v2_and_target_file_size(config, catalog, dataset):
    store_one(config, dataset)

    for identifier in ("test_versions", "execution_results"):
        table = catalog.load_table(f"nativedq.{identifier}")
        assert table.metadata.format_version == 2
        assert table.properties["write.target-file-size-bytes"] == str(
            TARGET_FILE_SIZE_BYTES
        )

    assert FORMAT_VERSION == 2
    assert TARGET_FILE_SIZE_BYTES == 134217728


def test_execution_table_day_partition_spec(config, catalog, dataset):
    store_one(config, dataset)

    table = catalog.load_table("nativedq.execution_results")
    spec = table.spec()

    assert len(spec.fields) == 1
    field = spec.fields[0]
    assert field.name == "executed_at_day"
    assert isinstance(field.transform, DayTransform)
    assert field.source_id == table.schema().find_field("executed_at").field_id


def test_execution_table_logical_schema_matches(config, catalog, dataset):
    store_one(config, dataset)

    table = catalog.load_table("nativedq.execution_results")
    expected = [
        (field.name, str(field.field_type))
        for field in EXECUTION_RESULTS_SCHEMA.fields
    ]
    actual = [(field.name, str(field.field_type)) for field in table.schema().fields]

    assert actual == expected
