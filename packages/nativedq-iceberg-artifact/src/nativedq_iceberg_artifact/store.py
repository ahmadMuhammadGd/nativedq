"""Iceberg-backed persistence of test definitions and execution metrics."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
from nativedq.abc.dq_artifact import ArtifactStore
from nativedq.definitions.dq_dataset import DQDataset
from nativedq.definitions.dq_test import DQTest
from nativedq.execution.dq_artifacts import (
    DQExecutionResultRecord,
    DQTestVersionRecord,
)
from nativedq.execution.dq_execution_result import DQExecutionResult
from pyiceberg.catalog import load_catalog
from pyiceberg.io.pyarrow import schema_to_pyarrow
from pyiceberg.schema import Schema
from pyiceberg.table import Table

from nativedq_iceberg_artifact.config import (
    IcebergArtifactStoreConfig,
    LocalStorageConfig,
    catalog_config,
)
from nativedq_iceberg_artifact.schemas import (
    EXECUTION_RESULTS_PARTITION_SPEC,
    EXECUTION_RESULTS_SCHEMA,
    TABLE_PROPERTIES,
    TEST_VERSIONS_SCHEMA,
)


class IcebergArtifactStore(ArtifactStore):
    """Persist test definitions and execution metrics to Iceberg."""

    def __init__(self, config: IcebergArtifactStoreConfig) -> None:
        self.config = config

    def store(self, dataset: DQDataset, results: DQExecutionResult) -> None:
        if not results.test_results:
            return

        records = _execution_records(results=results, dataset=dataset)
        definitions = _definition_records(
            results,
            registered_at=datetime.now(UTC),
        )

        self._write(definitions, records)

    def _write(
        self,
        definitions: list[DQTestVersionRecord],
        executions: list[DQExecutionResultRecord],
    ) -> None:
        _prepare_warehouse(self.config)

        catalog = load_catalog(
            self.config.catalog.name,
            **catalog_config(self.config),
        )
        catalog.create_namespace_if_not_exists(self.config.namespace)

        test_table = catalog.create_table_if_not_exists(
            _identifier(self.config.namespace, self.config.test_table),
            schema=TEST_VERSIONS_SCHEMA,
            properties=TABLE_PROPERTIES,
        )
        execution_table = catalog.create_table_if_not_exists(
            _identifier(self.config.namespace, self.config.execution_table),
            schema=EXECUTION_RESULTS_SCHEMA,
            partition_spec=EXECUTION_RESULTS_PARTITION_SPEC,
            properties=TABLE_PROPERTIES,
        )

        registered_versions = _registered_versions(test_table)
        new_definitions = [
            record
            for record in definitions
            if record.test_version not in registered_versions
        ]

        if new_definitions:
            test_table.append(_to_arrow(new_definitions, test_table.schema()))

        if executions:
            execution_table.append(_to_arrow(executions, execution_table.schema()))


def _identifier(namespace: str, table: str) -> str:
    return f"{namespace}.{table}"


def _prepare_warehouse(config: IcebergArtifactStoreConfig) -> None:
    if isinstance(config.storage, LocalStorageConfig):
        Path(config.storage.warehouse).mkdir(
            parents=True,
            exist_ok=True,
        )


def _definition_records(
    results: DQExecutionResult,
    registered_at: datetime,
) -> list[DQTestVersionRecord]:
    """Build one validated record per unique test version."""

    records: dict[str, DQTestVersionRecord] = {}

    for result in results.test_results:
        test: DQTest = result.test

        if test.version in records:
            continue

        records[test.version] = DQTestVersionRecord(
            test_version=test.version,
            test_name=test.name,
            description=test.description,
            target_engine=test.target_engine,
            implementation=test.implementation_path,
            registered_at=registered_at,
        )

    return list(records.values())


def _execution_records(
    results: DQExecutionResult,
    dataset: DQDataset,
) -> list[DQExecutionResultRecord]:
    """Build validated execution records with flattened dataset identity."""

    executed_at = results.generated_at

    if executed_at.tzinfo is None:
        executed_at = executed_at.replace(tzinfo=UTC)
    else:
        executed_at = executed_at.astimezone(UTC)

    metadata = (
        json.dumps(results.metadata, sort_keys=True, default=str)
        if results.metadata
        else None
    )

    return [
        DQExecutionResultRecord(
            execution_uuid=results.uuid,
            database=dataset.database,
            namespace=dataset.namespace,
            schema_name=dataset.schema_name,
            table_name=dataset.table_name,
            physical_path=dataset.physical_path,
            dataset_id=dataset.uuid,
            dataset_name=dataset.name,
            test_version=result.test.version,
            test_name=result.test.name,
            target_engine=result.test.target_engine,
            executed_at=executed_at,
            status=result.status,
            failed_percentage=result.failed_percentage,
            failed_rows=result.failed_rows,
            evaluated_rows=result.evaluated_rows,
            metadata=metadata,
        )
        for result in results.test_results
    ]


def _registered_versions(table: Table) -> set[str]:
    """Return test versions already registered in Iceberg."""

    arrow = table.scan(selected_fields=("test_version",)).to_arrow()

    return set(arrow.column("test_version").to_pylist())


def _to_arrow(
    records: list[DQTestVersionRecord] | list[DQExecutionResultRecord],
    schema: Schema,
) -> pa.Table:
    """Serialize validated Pydantic records using the Iceberg schema."""

    rows = [record.model_dump(mode="python") for record in records]

    return pa.Table.from_pylist(rows, schema=schema_to_pyarrow(schema))
