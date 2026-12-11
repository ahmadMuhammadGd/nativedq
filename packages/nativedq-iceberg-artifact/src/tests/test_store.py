import json
from datetime import UTC, datetime, timedelta, timezone

import pyarrow as pa
import pytest
from artifact_helpers import make_dataset, make_result, make_test_result
from nativedq import dq_test
from nativedq_iceberg_artifact.schemas import (
    EXECUTION_RESULTS_SCHEMA,
    TEST_VERSIONS_SCHEMA,
)
from nativedq_iceberg_artifact.store import IcebergArtifactStore
from pyiceberg.io.pyarrow import schema_to_pyarrow
from pyiceberg.types import StringType


@dq_test
def column_test(column: str = "default"):
    """Test definition used by store tests."""
    return column


@dq_test
def other_test(value: str = "x"):
    """Another test definition."""
    return value


def bound_column_test():
    return dq_test(name="column_test")(column_test.func)


def execution(
    test_results=None,
    *,
    metadata=None,
    execution_uuid=None,
    result_df=None,
    failures_df=None,
    generated_at=None,
):
    if test_results is None:
        test_results = [make_test_result(bound_column_test())]
    return make_result(
        test_results,
        metadata=metadata,
        execution_uuid=execution_uuid,
        result_df=result_df,
        failures_df=failures_df,
        generated_at=generated_at,
    )


def read_rows(catalog, table) -> list[dict]:
    return catalog.load_table(f"nativedq.{table}").scan().to_arrow().to_pylist()


class TestEmptyAndDatasetValidation:
    def test_empty_execution_creates_nothing(self, config, dataset, tmp_path):
        IcebergArtifactStore(config).store(dataset, make_result([]))

        assert not (tmp_path / "catalog.db").exists()
        assert not (tmp_path / "warehouse").exists()

    def test_dataset_without_identity_raises_before_side_effects(
        self, config, tmp_path
    ):
        from nativedq.definitions.dq_dataset import DQDataset

        dataset = DQDataset(name="anonymous")

        with pytest.raises(ValueError, match="Cannot generate dataset UUID"):
            IcebergArtifactStore(config).store(dataset, execution())

        assert not (tmp_path / "catalog.db").exists()
        assert not (tmp_path / "warehouse").exists()


class TestDefinitionPersistence:
    def test_first_registration_appends_one_definition(self, config, catalog, dataset):
        IcebergArtifactStore(config).store(dataset, execution())

        rows = read_rows(catalog, "test_versions")
        assert len(rows) == 1
        assert rows[0]["test_version"] == bound_column_test().version
        assert rows[0]["test_name"] == "column_test"
        assert rows[0]["implementation"].endswith(".column_test")

    def test_repeated_executions_register_one_definition(
        self, config, catalog, dataset
    ):
        store = IcebergArtifactStore(config)
        store.store(dataset, execution())
        store.store(
            dataset,
            execution(
                execution_uuid="00000000-0000-0000-0000-000000000002",
            ),
        )

        assert len(read_rows(catalog, "test_versions")) == 1
        assert len(read_rows(catalog, "execution_results")) == 2

    def test_duplicate_versions_inside_one_batch_are_deduplicated(
        self, config, catalog, dataset
    ):
        test = bound_column_test()
        result = execution(
            [
                make_test_result(test, failed_rows=1),
                make_test_result(test, failed_rows=2),
            ],
            execution_uuid="00000000-0000-0000-0000-000000000001",
        )

        IcebergArtifactStore(config).store(dataset, result)

        assert len(read_rows(catalog, "test_versions")) == 1
        assert len(read_rows(catalog, "execution_results")) == 2


class TestExecutionPersistence:
    def test_one_row_per_test_result_sharing_execution_uuid(
        self, config, catalog, dataset
    ):
        execution_uuid = "11111111-1111-1111-1111-111111111111"
        result = execution(
            [
                make_test_result(bound_column_test(), status="PASS"),
                make_test_result(
                    other_test,
                    status="FAILED",
                    failed_percentage=25.0,
                    failed_rows=5,
                    evaluated_rows=20,
                ),
            ],
            execution_uuid=execution_uuid,
        )

        IcebergArtifactStore(config).store(dataset, result)

        rows = read_rows(catalog, "execution_results")
        assert len(rows) == 2
        assert {row["test_name"] for row in rows} == {"column_test", "other_test"}
        assert {str(row["execution_uuid"]) for row in rows} == {execution_uuid}

        by_name = {row["test_name"]: row for row in rows}
        assert by_name["other_test"]["status"] == "FAILED"
        assert by_name["other_test"]["failed_percentage"] == 25.0
        assert by_name["other_test"]["failed_rows"] == 5
        assert by_name["other_test"]["evaluated_rows"] == 20

    def test_dataset_identity_is_persisted(self, config, catalog):
        dataset = make_dataset(
            name="orders",
            physical_path="s3://bucket/orders",
            database="analytics",
            namespace="sales",
            schema_name="public",
            table_name="orders",
        )

        IcebergArtifactStore(config).store(dataset, execution())

        [row] = read_rows(catalog, "execution_results")
        assert row["dataset_id"] == dataset.uuid
        assert row["dataset_name"] == "orders"
        assert row["physical_path"] == "s3://bucket/orders"
        assert row["database"] == "analytics"
        assert row["namespace"] == "sales"
        assert row["schema_name"] == "public"
        assert row["table_name"] == "orders"

    def test_unknown_metric_counts_are_null(self, config, catalog, dataset):
        result = execution(
            [
                make_test_result(
                    bound_column_test(), failed_rows=None, evaluated_rows=None
                )
            ]
        )

        IcebergArtifactStore(config).store(dataset, result)

        [row] = read_rows(catalog, "execution_results")
        assert row["failed_rows"] is None
        assert row["evaluated_rows"] is None

    def test_metadata_is_json(self, config, catalog, dataset):
        result = execution(metadata={"b": 2, "a": 1})

        IcebergArtifactStore(config).store(dataset, result)

        [row] = read_rows(catalog, "execution_results")
        assert json.loads(row["metadata"]) == {"a": 1, "b": 2}

    def test_generated_at_is_normalized_to_utc(self, config, catalog, dataset):
        offset = timezone(timedelta(hours=5, minutes=30))
        generated_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=offset)

        IcebergArtifactStore(config).store(
            dataset, execution(generated_at=generated_at)
        )

        [row] = read_rows(catalog, "execution_results")
        assert row["executed_at"] == generated_at.astimezone(UTC)
        assert row["executed_at"].utcoffset() == timedelta(0)

    def test_naive_generated_at_is_treated_as_utc(self, config, catalog, dataset):
        IcebergArtifactStore(config).store(
            dataset, execution(generated_at=datetime(2026, 1, 2, 3, 4, 5))
        )

        [row] = read_rows(catalog, "execution_results")
        assert row["executed_at"] == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)

    def test_rows_are_partitioned_by_utc_day(self, config, catalog, dataset):
        store = IcebergArtifactStore(config)
        for day in (1, 3):
            store.store(
                dataset,
                execution(
                    generated_at=datetime(2026, 1, day, 12, tzinfo=UTC),
                    execution_uuid=f"00000000-0000-0000-0000-00000000000{day}",
                ),
            )

        partitions = catalog.load_table(
            "nativedq.execution_results"
        ).inspect.partitions().to_pylist()
        days = {row["partition"]["executed_at_day"] for row in partitions}

        assert days == {datetime(2026, 1, 1).date(), datetime(2026, 1, 3).date()}

    def test_frames_are_not_accessed(self, config, catalog, dataset):
        class Untouchable:
            def __getattr__(self, name):
                raise AssertionError(f"frame.{name} was accessed")

            def __repr__(self):
                raise AssertionError("frame was reproduced")

        frame = Untouchable()
        result = execution(failures_df=frame, result_df=frame)

        IcebergArtifactStore(config).store(dataset, result)

        assert result.failures_df is frame
        assert result.result_df is frame
        assert len(read_rows(catalog, "execution_results")) == 1

    def test_store_does_not_mutate_result(self, config, dataset):
        result = execution(
            [
                make_test_result(bound_column_test(), failed_rows=1),
                make_test_result(other_test, status="FAILED", failed_percentage=10.0),
            ]
        )
        before = result.model_dump()

        IcebergArtifactStore(config).store(dataset, result)

        assert result.model_dump() == before


class TestSchemaEvolution:
    def test_additive_evolution_appends_with_null_for_older_rows(
        self, config, catalog, dataset
    ):
        store = IcebergArtifactStore(config)
        store.store(dataset, execution())

        table = catalog.load_table("nativedq.execution_results")
        table.update_schema().add_column("extra", StringType()).commit()

        store.store(
            dataset,
            execution(
                execution_uuid="44444444-4444-4444-4444-444444444444",
                generated_at=datetime(2026, 1, 3, tzinfo=UTC),
            ),
        )

        rows = read_rows(catalog, "execution_results")
        assert len(rows) == 2
        assert all(row["extra"] is None for row in rows)

    def test_incompatible_append_is_rejected(self, config, catalog, dataset):
        store = IcebergArtifactStore(config)
        store.store(dataset, execution())

        table = catalog.load_table("nativedq.execution_results")
        bad = pa.Table.from_pylist(
            [{"test_version": 1}],
            schema=pa.schema([pa.field("test_version", pa.int64(), nullable=False)]),
        )

        with pytest.raises(ValueError, match="Mismatch in fields"):
            table.append(bad)

        assert len(read_rows(catalog, "execution_results")) == 1


class TestLocalBackend:
    def test_warehouse_directory_is_created(self, config, dataset, tmp_path):
        IcebergArtifactStore(config).store(dataset, execution())

        assert (tmp_path / "warehouse").is_dir()

    def test_existing_warehouse_is_reused(self, config, catalog, dataset, tmp_path):
        warehouse = tmp_path / "warehouse"
        warehouse.mkdir()
        marker = warehouse / "marker.txt"
        marker.write_text("keep me")

        store = IcebergArtifactStore(config)
        store.store(dataset, execution())
        store.store(
            dataset,
            execution(execution_uuid="55555555-5555-5555-5555-555555555555"),
        )

        assert marker.read_text() == "keep me"
        assert len(read_rows(catalog, "execution_results")) == 2

    def test_tables_match_declared_schemas(self, config, catalog, dataset):
        IcebergArtifactStore(config).store(dataset, execution())

        for identifier, schema in (
            ("test_versions", TEST_VERSIONS_SCHEMA),
            ("execution_results", EXECUTION_RESULTS_SCHEMA),
        ):
            table = catalog.load_table(f"nativedq.{identifier}")
            assert [
                (field.name, str(field.field_type))
                for field in table.schema().fields
            ] == [
                (field.name, str(field.field_type)) for field in schema.fields
            ]
            assert schema_to_pyarrow(schema).names == [
                field.name for field in schema.fields
            ]
