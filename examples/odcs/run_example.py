"""Run the example ODCS contract end to end.

The example builds a small local DataFrame, executes the contract's quality
rules with per-row failure records, and persists the execution to a local
Iceberg warehouse before reading the metrics back.
"""

import os
import sys
from pathlib import Path

from nativedq.definitions.dq_dataset import DQDataset
from nativedq.odcs import ODCSContract, execute_contract
from nativedq.runtime.loaders import load_executor
from nativedq_iceberg_artifact import IcebergArtifactStore, IcebergArtifactStoreConfig
from nativedq_iceberg_artifact.config import (
    CatalogConfig,
    LocalStorageConfig,
    catalog_config,
)
from nativedq_spark35_executor import Spark35ExecutorConfig
from pyiceberg.catalog import load_catalog
from pyspark.sql import SparkSession

HERE = Path(__file__).resolve().parent
CONTRACT_PATH = HERE / "customers.odcs.yaml"
BUILD_DIR = HERE / "build"


def main() -> None:
    # The contract references ``quality.not_null`` and ``quality.positive``.
    sys.path.insert(0, str(HERE))

    # Spark workers must use the interpreter running this example.
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

    spark = (
        SparkSession.builder.master("local[1]")
        .appName("nativedq-odcs-example")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    try:
        df = spark.createDataFrame(
            [
                (1, "ada@example.com", 34),
                (2, None, 28),
                (3, "grace@example.com", None),
                (4, "alan@example.com", -5),
            ],
            "id int, email string, age int",
        )

        # The dataset identity is what ties the execution to a real table.
        dataset = DQDataset(
            name="customers",
            df=df,
            database="example",
            namespace="sales",
            schema_name="public",
            table_name="customers",
        )

        contract = ODCSContract.load(CONTRACT_PATH)

        """
        You can also import executor directly

        from nativedq_spark35_executor import Spark35Executor
        spark_executor = Spark35Executor(Spark35ExecutorConfig(df=df))
        """

        spark_executor = load_executor(
            name="spark35",
            config=Spark35ExecutorConfig(df=df, emit_failure_records=True),
        )
        result = execute_contract(contract, spark_executor)

        print(f"Contract {contract.contract.id} ({contract.contract.apiVersion})")
        print()

        for item in result.test_results:
            test = item.test
            print(f"{test.contract_rule_id} -> {test.name}")
            print(
                f"  {item.status}: "
                f"{item.failed_rows}/{item.evaluated_rows} rows failed "
                f"({item.failed_percentage:.1f}%)"
            )

        print()
        print("Row-level failures per test index (_dq_violations bitmaps):")
        for row in result.result_df.orderBy("id").collect():
            print(f"  id={row['id']}: {row['_dq_violations']}")

        print()
        print("Per-row failure records:")
        failures = result.failures_df.select(
            "id",
            "email",
            "age",
            "_dq_rule_id",
            "_dq_test_name",
            "_dq_failure_kind",
        ).orderBy("id", "_dq_rule_id")
        for row in failures.collect():
            print(
                f"  id={row['id']} rule={row['_dq_rule_id']}"
                f" ({row['_dq_failure_kind']}):"
                f" email={row['email']!r} age={row['age']!r}"
            )

        # Persist the metrics to a local Iceberg warehouse. Nothing is written
        # unless the caller invokes the store; result frames stay in Spark.
        store_config = IcebergArtifactStoreConfig(
            storage=LocalStorageConfig(warehouse=str(BUILD_DIR / "warehouse")),
            catalog=CatalogConfig(
                type="sql",
                uri=f"sqlite:///{BUILD_DIR / 'catalog.db'}",
            ),
        )

        IcebergArtifactStore(store_config).store(dataset, result)
        print()
        print(f"Stored execution {result.uuid} in {store_config.storage.warehouse}")

        catalog = load_catalog(
            store_config.catalog.name,
            **catalog_config(store_config),
        )

        versions = (
            catalog.load_table(f"{store_config.namespace}.{store_config.test_table}")
            .scan()
            .to_arrow()
            .to_pylist()
        )
        print()
        print(f"Registered test versions ({len(versions)}):")
        for row in versions:
            print(f"  {row['test_name']} {row['test_version'][:12]}")

        executions = (
            catalog.load_table(
                f"{store_config.namespace}.{store_config.execution_table}"
            )
            .scan()
            .to_arrow()
            .to_pylist()
        )
        print()
        print(f"Execution results ({len(executions)}):")
        for row in executions:
            print(
                f"  {row['test_name']}: {row['status']} "
                f"{row['failed_rows']}/{row['evaluated_rows']} rows failed, "
                f"{row['table_name']} at {row['executed_at'].isoformat()}"
            )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
