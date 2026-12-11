"""Opt-in integration test against a real RustFS S3-compatible endpoint.

RustFS is provisioned through ``testcontainers``. The test is skipped unless
``DQT_RUSTFS_INTEGRATION=1`` is set, so the default suite stays fast and needs
neither Docker nor network access.

Run it with:

```bash
DQT_RUSTFS_INTEGRATION=1 uv run pytest \
  packages/nativedq-iceberg-artifact/src/tests/test_rustfs_integration.py
```

Override the image with ``DQT_RUSTFS_IMAGE``. The container is stopped and its
data discarded after the test.
"""

import os
import time
from datetime import UTC, date, datetime

import pytest
from artifact_helpers import make_dataset, make_result, make_test_result
from nativedq import dq_test
from nativedq_iceberg_artifact import IcebergArtifactStore, IcebergArtifactStoreConfig
from nativedq_iceberg_artifact.config import (
    CatalogConfig,
    S3StorageConfig,
    catalog_config,
)
from pyarrow.fs import S3FileSystem
from pyiceberg.catalog import load_catalog
from testcontainers.core.container import DockerContainer

ACCESS_KEY = "admin"
SECRET_KEY = "secret123"
BUCKET = "nativedq"


@dq_test
def rustfs_test(column: str):
    """Definition stored by the RustFS integration test."""
    return column


def _wait_for_bucket(endpoint: str) -> S3FileSystem:
    filesystem = S3FileSystem(
        endpoint_override=endpoint.removeprefix("http://"),
        access_key=ACCESS_KEY,
        secret_key=SECRET_KEY,
        region="us-east-1",
        scheme="http",
        allow_bucket_creation=True,
    )

    for attempt in range(60):
        try:
            filesystem.create_dir(BUCKET)
            return filesystem
        except OSError:
            if attempt == 59:
                raise
            time.sleep(1)

    raise AssertionError("RustFS did not become ready")


@pytest.fixture(scope="module")
def rustfs():
    container = DockerContainer(
        os.environ.get("DQT_RUSTFS_IMAGE", "rustfs/rustfs:latest"),
        env={
            "RUSTFS_ACCESS_KEY": ACCESS_KEY,
            "RUSTFS_SECRET_KEY": SECRET_KEY,
            "RUSTFS_ADDRESS": ":9000",
            "RUSTFS_OBS_LOGGER_LEVEL": "error",
        },
        command="/data",
        ports=[9000],
    )
    container.start()

    try:
        endpoint = (
            f"http://{container.get_container_host_ip()}:"
            f"{container.get_exposed_port(9000)}"
        )
        filesystem = _wait_for_bucket(endpoint)
        yield endpoint, filesystem
    finally:
        container.stop()


def test_store_roundtrip_against_rustfs(rustfs, tmp_path):
    endpoint, filesystem = rustfs
    config = IcebergArtifactStoreConfig(
        storage=S3StorageConfig(
            warehouse=f"s3://{BUCKET}/warehouse",
            endpoint=endpoint,
            region="us-east-1",
            access_key_id=ACCESS_KEY,
            secret_access_key=SECRET_KEY,
            path_style_access=True,
        ),
        catalog=CatalogConfig(type="sql", uri=f"sqlite:///{tmp_path}/catalog.db"),
    )
    test = dq_test(name="rustfs_test")(rustfs_test.func)
    dataset = make_dataset(name="rustfs-dataset", physical_path=f"s3://{BUCKET}/data")

    def execution(day: int, execution_uuid: str):
        return make_result(
            [make_test_result(test, failed_rows=None, evaluated_rows=7)],
            metadata={"source": "rustfs"},
            execution_uuid=execution_uuid,
            generated_at=datetime(2026, 2, day, 10, tzinfo=UTC),
        )

    store = IcebergArtifactStore(config)
    store.store(
        dataset,
        execution(1, "00000000-0000-0000-0000-000000000001"),
    )
    store.store(
        dataset,
        execution(2, "00000000-0000-0000-0000-000000000002"),
    )

    catalog = load_catalog(config.catalog.name, **catalog_config(config))
    assert sorted(catalog.list_tables("nativedq")) == [
        ("nativedq", "execution_results"),
        ("nativedq", "test_versions"),
    ]

    versions = (
        catalog.load_table("nativedq.test_versions").scan().to_arrow().to_pylist()
    )
    assert len(versions) == 1
    assert versions[0]["test_name"] == "rustfs_test"

    table = catalog.load_table("nativedq.execution_results")
    rows = table.scan().to_arrow().to_pylist()
    assert len(rows) == 2
    assert {row["dataset_id"] for row in rows} == {dataset.uuid}
    assert all(row["failed_rows"] is None for row in rows)
    assert {row["executed_at"].date() for row in rows} == {
        date(2026, 2, 1),
        date(2026, 2, 2),
    }

    partitions = {
        row["partition"]["executed_at_day"]
        for row in table.inspect.partitions().to_pylist()
    }
    assert partitions == {date(2026, 2, 1), date(2026, 2, 2)}

    data_files = filesystem.get_file_info(
        [
            f"{BUCKET}/warehouse/nativedq/execution_results/data/executed_at_day=2026-02-01",
            f"{BUCKET}/warehouse/nativedq/execution_results/data/executed_at_day=2026-02-02",
        ]
    )
    assert all(info.type.name == "Directory" for info in data_files)
