# artifact-store Specification

## Purpose

Persist data-quality test definitions and per-execution metrics independently of
the execution engine and of any reporting system, using an open, queryable table
format. The capability defines the engine-independent store interface and the
Iceberg-backed implementation, including configuration, schema, deduplication,
partitioning, and isolation from engine-native result frames.

Verified against `packages/nativedq-core/src/nativedq/abc/dq_artifact.py`,
`packages/nativedq-iceberg-artifact/src/nativedq_iceberg_artifact/`, and the
tests under `packages/nativedq-iceberg-artifact/src/tests/`.

## Requirements

### Requirement: Artifact store interface

The core SHALL define `DQArtifactStoreConfig` as a pydantic base model allowing
arbitrary types, and the abstract `ArtifactStore.store(dataset, results) -> None`
accepting a `DQDataset` and a `DQExecutionResult`.

The core SHALL NOT import or invoke a concrete artifact implementation, and no
executor, strategy, or contract-execution call SHALL invoke a store
automatically.

#### Scenario: A store accepts any executor's result

- **WHEN** a store implementation receives a `DQExecutionResult` from any engine
- **THEN** it accepts it without inspecting `result_df` or `failures_df`

#### Scenario: Persistence is caller-driven

- **WHEN** an executor finishes execution
- **THEN** no store is invoked on its behalf
- **AND** the caller decides whether and when to call `store()`

### Requirement: Composed store configuration

An Iceberg store SHALL be configured by composed `storage` and `catalog`
models with defaults `namespace="nativedq"`, `test_table="test_versions"`, and
`execution_table="execution_results"`.

`storage` SHALL be a discriminated union of S3-compatible storage and local
filesystem storage, selecting S3-compatible storage when `backend` is omitted
and rejecting any other backend.

#### Scenario: Defaults apply

- **WHEN** a store configuration supplies only `storage` and `catalog`
- **THEN** the namespace is `nativedq`
- **AND** the tables are `test_versions` and `execution_results`

#### Scenario: S3-compatible storage is the default backend

- **WHEN** a storage configuration omits `backend`
- **THEN** it is validated as S3-compatible storage

#### Scenario: Unknown backend is rejected

- **WHEN** a storage configuration sets an unsupported `backend`
- **THEN** validation raises an error naming the supported backends

### Requirement: Configuration validation

Storage, catalog, and table settings SHALL be validated before any catalog
side effect.

An empty warehouse, an S3 warehouse that is not an `s3://bucket/...` URI, a
local warehouse containing a URI scheme, malformed Iceberg identifiers, empty
namespace segments (`a..b`, `.a`, `a.`), or identical `test_table` and
`execution_table` names SHALL raise a validation error.

#### Scenario: Malformed warehouse is rejected

- **WHEN** an S3 warehouse is given as a filesystem path
- **THEN** configuration validation fails

#### Scenario: Empty namespace segment is rejected

- **WHEN** the namespace contains an empty segment such as `a..b`
- **THEN** configuration validation fails

#### Scenario: Identical table names are rejected

- **WHEN** `test_table` and `execution_table` are equal
- **THEN** configuration validation fails

### Requirement: Catalog and FileIO translation

The store SHALL translate composed configuration into `load_catalog`
properties containing the catalog type, the storage warehouse, the optional
catalog URI, catalog properties, and the backend's FileIO properties
(`py-io-impl` plus `s3.*` keys for S3-compatible storage).

User-supplied `properties` SHALL override generated defaults within their own
model, and catalog configuration SHALL NOT carry storage settings.

#### Scenario: FileIO properties are derived from storage

- **WHEN** an S3-compatible warehouse is configured with an endpoint and region
- **THEN** the generated properties include the S3 endpoint and region keys

#### Scenario: Catalog changes leave storage properties unchanged

- **WHEN** the catalog type or URI changes
- **THEN** the generated FileIO properties are unchanged

### Requirement: Persisted tables and schema

The store SHALL create the configured namespace and two Iceberg tables when they
are missing: test definitions and execution metrics.

Both tables SHALL use Iceberg format version 2, a target file size of 134217728
bytes (128 MiB), and explicitly assigned field IDs. Execution records SHALL
expose `execution_uuid`, dataset identity fields, `test_version`, `test_name`,
`tested_columns`, `target_engine`, `executed_at`, `status`,
`failed_percentage`, `failed_rows`, `evaluated_rows`, and `metadata`.

#### Scenario: Tables are created on first store

- **WHEN** a non-empty result is stored into an empty catalog
- **THEN** the namespace and both tables are created
- **AND** both tables report format version 2

#### Scenario: Execution table is partitioned by UTC day

- **WHEN** an execution table is created
- **THEN** it is partitioned by the day transform of `executed_at`

### Requirement: Version-deduplicated definition persistence

The store SHALL append one test-definition row per distinct `DQTest.version`,
identifying the test by name, description, target engine, and implementation
path, and SHALL NOT append a version already registered in the table.

Duplicate versions inside one `store()` call SHALL be collapsed, and a single
version scan SHALL cover the whole call. Definition parameters and configuration
columns SHALL be nullable and SHALL remain NULL.

#### Scenario: First registration appends one row

- **WHEN** two test results share one test version and are stored together
- **THEN** one definition row is written

#### Scenario: Repeat executions do not duplicate definitions

- **WHEN** the same test version is stored in two separate calls
- **THEN** one definition row exists and both executions are recorded

### Requirement: Execution metric persistence

The store SHALL append one execution row per test result, sharing
`DQExecutionResult.uuid` as `execution_uuid`, and SHALL flatten the supplied
`DQDataset` identity into each row.

Unknown `failed_rows` or `evaluated_rows` SHALL be persisted as NULL rather than
zero, non-empty execution metadata SHALL be persisted as sorted JSON, and an
empty metadata mapping SHALL be persisted as NULL.

#### Scenario: One row per test result

- **WHEN** an execution result contains two test results
- **THEN** two execution rows are written with the same `execution_uuid`

#### Scenario: Unknown counts stay null

- **WHEN** a test result has no evaluated-row count
- **THEN** the stored count is NULL

#### Scenario: Dataset identity is flattened

- **WHEN** the dataset carries a physical path and table coordinates
- **THEN** `dataset_id` is the dataset's UUID and the coordinate fields are copied

### Requirement: Timestamp normalization

`executed_at` SHALL come from `DQExecutionResult.generated_at`. Naive values
SHALL be treated as UTC, and timezone-aware values SHALL be converted to UTC
before persistence and partitioning.

#### Scenario: Aware timestamps are converted to UTC

- **WHEN** a result is generated with a non-UTC offset
- **THEN** the stored `executed_at` is the UTC equivalent

#### Scenario: Naive timestamps are treated as UTC

- **WHEN** a result is generated with a naive datetime
- **THEN** the stored `executed_at` has UTC timezone information

### Requirement: Empty, invalid, and unsupported input

An execution result with no test results SHALL return without touching the
catalog: no namespace, tables, or local warehouse directory SHALL be created.

A dataset without `physical_path` or `database` and `table_name` SHALL raise
`ValueError` before any catalog side effect.

Engine-native frames SHALL never be read, serialized, or collected, and the
supplied result and its test results SHALL NOT be modified on success or on a
propagated failure.

#### Scenario: Empty execution has no side effects

- **WHEN** a result with no test results is stored
- **THEN** no catalog, namespace, table, or warehouse directory is created

#### Scenario: Dataset without identity is rejected early

- **WHEN** the dataset provides neither a physical path nor database and table
- **THEN** `store()` raises `ValueError` before any side effect

#### Scenario: Frames are never touched

- **WHEN** a result carries engine-native frames
- **THEN** the store writes its records without accessing them
- **AND** the result is unchanged afterwards

### Requirement: Schema evolution and write failure

Appends SHALL use the current table schema so that added nullable columns are
readable for older records. An append incompatible with the table schema SHALL
raise instead of dropping data.

#### Scenario: Additive column receives NULL for older rows

- **WHEN** a nullable column is added between two store calls
- **THEN** the new append succeeds and older rows read NULL for that column

#### Scenario: Incompatible append is rejected

- **WHEN** an append does not match the table schema
- **THEN** the write fails
- **AND** previously written rows remain unchanged
