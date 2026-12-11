# Artifact package: `nativedq-iceberg-artifact`

## Purpose and architectural role

`nativedq-iceberg-artifact` persists data-quality test definitions and
per-execution metrics in Apache Iceberg tables. It implements the core,
engine-independent `ArtifactStore` interface, so any executor's
`DQExecutionResult` can be stored through the same contract.

The package owns the Iceberg implementation only. It does not execute tests,
inspect source data, modify the supplied result, or persist engine-native
`result_df` frames. Persistence remains a caller action; no executor or
contract execution invokes a store automatically.

See [Core and adapter architecture](../architecture/core-adapter.md).

## Responsibilities and boundaries

Responsibilities:

- Translate composed storage and catalog configuration into PyIceberg
  `load_catalog` properties.
- Create the configured namespace and both tables when they are missing.
- Append test-definition versions without duplicating an already-registered
  version.
- Append one execution record per test result.
- Flatten the supplied `DQDataset` identity into each execution record.
- Persist execution metadata as JSON.

Boundaries:

- Depends on `nativedq` for result, definition, and interface types; the core
  does not depend on this package.
- Depends on `pyiceberg` and `pyarrow` for table storage.
- Does not collect, serialize, or copy `result_df` or `failures_df`.
- Does not implement reporting, dashboards, KPI tables, store discovery, or
  automatic persistence during execution.

## Installation and dependencies

`requires-python = ">=3.12"`.

| Dependency | Constraint | Purpose |
| --- | --- | --- |
| `nativedq` | `>=0.1,<0.2` | core models and the `ArtifactStore` interface |
| `pyiceberg[pyiceberg-core]` | `>=0.12,<0.13` | Iceberg catalog, table access, and day-transform partitioning |
| `pyarrow` | `>=15` | Arrow record construction and Parquet I/O |

Install a built wheel:

```bash
uv build --package nativedq-iceberg-artifact
python -m pip install dist/nativedq_iceberg_artifact-0.1.0-py3-none-any.whl
```

The distribution declares no extras.

## Public APIs and extension points

| API | Module | Description |
| --- | --- | --- |
| `IcebergArtifactStore` | `nativedq_iceberg_artifact` | `ArtifactStore` implementation backed by Iceberg |
| `IcebergArtifactStoreConfig` | `nativedq_iceberg_artifact` | composed store configuration |
| `S3StorageConfig` | `nativedq_iceberg_artifact.config` | S3-compatible storage settings |
| `LocalStorageConfig` | `nativedq_iceberg_artifact.config` | local filesystem storage settings |
| `StorageConfig` | `nativedq_iceberg_artifact.config` | discriminated union of the storage backends |
| `CatalogConfig` | `nativedq_iceberg_artifact.config` | catalog settings, independent of storage |
| `catalog_config(config)` | `nativedq_iceberg_artifact.config` | translates configuration into `load_catalog` properties |

The core interface lives in `nativedq.abc.dq_artifact`:

- `DQArtifactStoreConfig` — pydantic base model with arbitrary types allowed.
- `ArtifactStore.store(dataset: DQDataset, results: DQExecutionResult) -> None`.

## Usage

```python
from nativedq_iceberg_artifact import IcebergArtifactStore, IcebergArtifactStoreConfig
from nativedq_iceberg_artifact.config import CatalogConfig, LocalStorageConfig

config = IcebergArtifactStoreConfig(
    storage=LocalStorageConfig(warehouse="/tmp/dqt-warehouse"),
    catalog=CatalogConfig(type="sql", uri="sqlite:////tmp/dqt-catalog.db"),
)

store = IcebergArtifactStore(config)
store.store(dataset, result)  # dataset is a DQDataset; result any DQExecutionResult
```

An empty `DQExecutionResult` returns without touching the catalog: no
namespace, tables, or warehouse directory are created.

## Configuration and supported options

Storage is a discriminated union. When `backend` is omitted, S3-compatible
storage is selected.

`S3StorageConfig`:

| Field | Type / default | Meaning |
| --- | --- | --- |
| `backend` | `"s3"` | selects S3-compatible storage |
| `warehouse` | required `str` | `s3://bucket/prefix` warehouse URI |
| `endpoint` | `str \| None` | custom S3-compatible endpoint (MinIO, RustFS, ...) |
| `region` | `str \| None` | storage region |
| `access_key_id` | `str \| None` | explicit access key |
| `secret_access_key` | `str \| None` | explicit secret key |
| `session_token` | `str \| None` | explicit session token |
| `path_style_access` | `bool \| None` | path-style bucket addressing |
| `properties` | `Dict[str, str]` | additional FileIO properties |

`LocalStorageConfig`:

| Field | Type / default | Meaning |
| --- | --- | --- |
| `backend` | `"local"` | selects local filesystem storage |
| `warehouse` | required `str` | local filesystem warehouse path |
| `properties` | `Dict[str, str]` | additional FileIO properties |

`CatalogConfig`:

| Field | Type / default | Meaning |
| --- | --- | --- |
| `name` | `"nativedq"` | catalog name passed to `load_catalog` |
| `type` | required `str` | PyIceberg catalog type (`sql`, `rest`, `glue`, ...) |
| `uri` | `str \| None` | catalog connection URI |
| `properties` | `Dict[str, str]` | extra catalog properties |

`IcebergArtifactStoreConfig`:

| Field | Type / default | Meaning |
| --- | --- | --- |
| `storage` | required | S3 or local storage configuration |
| `catalog` | required | catalog configuration |
| `namespace` | `"nativedq"` | Iceberg namespace for both tables |
| `test_table` | `"test_versions"` | test-definition table name |
| `execution_table` | `"execution_results"` | execution-metric table name |

Validation raises pydantic `ValidationError` for:

- an empty warehouse;
- an S3 warehouse that is not an `s3://bucket/...` URI;
- a local warehouse containing a URI scheme;
- an unsupported storage backend;
- malformed catalog or table identifiers;
- namespace segments that are empty or malformed (`a..b`, `.a`, `a.`);
- identical `test_table` and `execution_table` names.

Storage properties are translated into the FileIO map (`py-io-impl` plus the
`s3.*` keys). Catalog properties and FileIO properties are combined for
`load_catalog`; user-supplied `properties` override generated defaults within
their own model. The catalog configuration never carries storage settings.

## Guarantees

- **Definitions.** One row per distinct `DQTest.version`. Versions already in
  `test_versions` are not appended again; duplicate versions inside a batch are
  collapsed. A single version scan covers the whole `store()` call.
- **Executions.** One `execution_results` row per test result. All rows from one
  call share the `DQExecutionResult.uuid` as `execution_uuid`.
- **Missing counts.** Unknown `failed_rows` or `evaluated_rows` are stored as
  NULL, not zero.
- **Timestamps.** `executed_at` comes from `DQExecutionResult.generated_at`.
  Naive values are treated as UTC; aware values are converted to UTC.
- **Dataset identity.** `dataset_id` is `DQDataset.uuid`; `dataset_name` and the
  database/namespace/schema/table/physical-path fields come from the dataset.
  A dataset without `physical_path` or `database` + `table_name` raises
  `ValueError` before any catalog side effect.
- **Metadata.** Non-empty `DQExecutionResult.metadata` is persisted as sorted
  JSON; otherwise the column is NULL.
- **Partitioning.** `execution_results` is partitioned by the UTC calendar day
  of `executed_at` (`executed_at_day`).
- **Table properties.** Both tables use Iceberg format version 2 and
  `write.target-file-size-bytes = 134217728` (128 MiB).
- **Result isolation.** `result_df` and `failures_df` are never read,
  serialized, or collected. The supplied `DQExecutionResult` and its test
  results are not modified on success or when an error propagates.
- **Schema evolution.** Appends use the current table schema. Newly added
  nullable columns receive NULL for older records; incompatible schema changes
  raise instead of dropping data.

## Compatibility constraints

- Python `>=3.12`.
- Core `nativedq>=0.1,<0.2`.
- PyIceberg `>=0.12,<0.13`; the configuration translation targets that version's
  `load_catalog` properties.
- Iceberg format version 2 tables, as required by the artifact-store
  specification.

## Testing and development

```bash
uv run pytest packages/nativedq-iceberg-artifact/src/tests
```

Tests use a local SQLite Iceberg catalog and a local filesystem warehouse; no
AWS credentials or network access are required.

The S3-compatible path is exercised against a RustFS container with
`testcontainers`; it is opt-in because it needs Docker:

```bash
DQT_RUSTFS_INTEGRATION=1 uv run pytest \
  packages/nativedq-iceberg-artifact/src/tests/test_rustfs_integration.py
```

## Known limitations

- Definition and execution appends are separate commits. A failure between them
  can leave definitions without execution rows; there is no cross-table
  transaction.
- RustFS is the only real S3-compatible endpoint exercised; credential chains,
  retries, and concurrency are not covered.
- Persistence is caller-driven. There is no store discovery, entry-point group,
  automatic persistence during execution, KPI table, or reporting layer.
- Row-level failures remain in `result_df`/`failures_df` and are not
  persisted; only definition and metric records are written.
