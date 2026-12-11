# Proposal

## Why

`DQExecutionResult` currently lives only in memory: every execution loses its
test versions and metrics when the process exits, so "what was tested, which
version ran, when, and what did it report" cannot be answered after the fact.
The `artifact-store` capability spec already defines the intended behavior, but
no package implements it, the core interface module is misspelled and
unexported, and `docs/packages/core.md` still states that no persistence layer
exists. This change turns that agreed specification into working, tested code.

## What Changes

- Add a core, engine-independent artifact interface: `DQArtifactStoreConfig`
  (pydantic base model, arbitrary types allowed) and the abstract
  `ArtifactStore.store(results: DQExecutionResult) -> None`. Move it from the
  misspelled, unexported module `nativedq/abc/dq_artificat.py` to
  `nativedq/abc/dq_artifact.py`. **BREAKING** only for anyone importing the
  untracked misspelled path; no released or tracked code imports it.
- Add a new workspace member `packages/nativedq-iceberg-artifact`
  (distribution `nativedq-iceberg-artifact`, import package
  `nativedq_iceberg_artifact`) that implements the interface with Apache
  Iceberg through PyIceberg.
- Implement `IcebergArtifactStoreConfig` with the spec's defaults
  (`namespace="nativedq"`, `test_table="test_versions"`,
  `execution_table="execution_results"`, catalog name `nativedq`) composed from
  independent configuration models: a discriminated storage union with
  S3-compatible storage as the default backend and local filesystem storage as
  an alternative, plus catalog configuration
  (`CatalogConfig(type=..., uri=..., properties=...)`) that carries no storage
  settings.
- Implement persistence: version-deduplicated test-definition rows, one
  execution-metric row per test result, UTC-normalized `executed_at`
  partitioned by calendar day, canonical-JSON parameters/configuration/
  metadata, `tested_columns` extraction, no `result_df` persistence, and no
  mutation of the supplied result.
- Add the artifact package to the workspace and packaging documentation:
  package document under `docs/packages/`, index/architecture/packaging/
  development/implementation-status updates, and install/build commands for
  the new distribution.
- Add tests for configuration validation, serialization, timestamp and dataset
  resolution, deduplication, partitioning, schema evolution, local storage,
  and no-`result_df`/immutability guarantees, using a local SQLite Iceberg
  catalog and local warehouse (no AWS credentials required).

## Capabilities

### New Capabilities

None. The behavior is already specified by the existing `artifact-store`
capability; this change implements it rather than defining new behavior.

### Modified Capabilities

None. No requirement in `openspec/specs/artifact-store/spec.md` changes, so no
delta spec is written and the change declares `skip_specs: true`. That spec
remains the source of truth and is not restated or rewritten here.

## Impact

- **Code**: new distribution `packages/nativedq-iceberg-artifact`; new core
  module `nativedq/abc/dq_artifact.py`; the misspelled
  `nativedq/abc/dq_artificat.py` is removed.
- **Public interfaces**: `ArtifactStore`, `DQArtifactStoreConfig`,
  `IcebergArtifactStore`, and `IcebergArtifactStoreConfig` are introduced.
  `Store` implementations must accept any executor's `DQExecutionResult`.
- **Dependencies**: the artifact distribution declares `pyiceberg` and
  `pyarrow`; the core gains no new dependency. `uv.lock` and the workspace
  member list change.
- **Persisted schema**: two Iceberg tables (`test_versions`,
  `execution_results`) with the columns fixed by the spec; `execution_results`
  is partitioned by UTC day of `executed_at`.
- **Docs**: `docs/packages/core.md` no longer claims persistence is absent;
  packaging, development, architecture, and implementation-status documents
  gain the new distribution.
- **Out of scope**: automatic invocation of the store from executors, store
  entry-point discovery, KPI/materialized tables, reporting, row-level
  persistence, and S3/Glue/MinIO/RustFS integration tests against real
  endpoints.
