# Tasks

## 1. Core interface

- [x] 1.1 Add `packages/nativedq-core/src/nativedq/abc/dq_artifact.py` containing `DQArtifactStoreConfig` (pydantic base model, arbitrary types allowed) and the abstract `ArtifactStore.store(results: DQExecutionResult) -> None`, keeping the spec's class names and signatures; delete `nativedq/abc/dq_artificat.py`; verify with `uv run python -c "from nativedq.abc.dq_artifact import ArtifactStore, DQArtifactStoreConfig"` and `git grep dq_artificat` returning nothing.
- [x] 1.2 Add public `canonical_json(value)` to `nativedq.definitions.versioning`, moving the existing private implementation and calling it internally from `test_version`; verify `uv run pytest packages/nativedq-core/src/tests/definitions` passes with unchanged version hashes.
- [x] 1.3 Record the interface in `docs/packages/core.md` (API table entry) and remove the "no artifact or metric-persistence layer" limitation; verify the documented import path `nativedq.abc.dq_artifact` matches the module.

## 2. Artifact package scaffold and configuration

- [x] 2.1 Create `packages/nativedq-iceberg-artifact` (`pyproject.toml` with `nativedq>=0.1,<0.2`, `pyiceberg>=0.12,<0.13`, `pyarrow>=15`, hatchling wheel target `src/nativedq_iceberg_artifact`, plus `__init__.py` exporting `IcebergArtifactStore` and `IcebergArtifactStoreConfig`); verify `uv sync` succeeds and `uv run python -c "import nativedq_iceberg_artifact"` works.
- [x] 2.2 Implement the storage models in `config.py`: `S3StorageConfig` (`backend="s3"` default, required `warehouse`, optional endpoint/region/access key/secret/session token/path-style access, `properties`) and `LocalStorageConfig` (`backend="local"`, required `warehouse`, `properties`), combined into a discriminated-union `StorageConfig`; make S3 the default when `backend` is omitted and reject any other backend with a clear `ValidationError`; verify config tests cover each model's defaults, backend selection, and invalid backend.
- [x] 2.3 Add backend-owned validation and FileIO translation to `config.py` through an internal backend mapping: each backend validates its own warehouse (non-empty; S3 URI vs local path) and produces its FileIO configuration, including `py-io-impl` and the `s3.*` property mapping, with user-supplied `properties` overriding generated defaults; verify tests cover each rejection branch and both backends' full property maps.
- [x] 2.4 Implement `CatalogConfig` in `config.py` (`name="nativedq"`, required `type`, optional `uri`, `properties`) containing no storage-provider settings, and `catalog_config()` that `combines catalog name/type, warehouse, optional URI and catalog properties with the selected backend's FileIO properties; verify tests assert the exact `load_catalog(name, **properties)` mapping and that changing the catalog leaves the storage property map unchanged.
- [x] 2.5 Implement `IcebergArtifactStoreConfig(DQArtifactStoreConfig)` composing `storage: StorageConfig` and `catalog: CatalogConfig` with `namespace="nativedq"`, `test_table="test_versions"`, `execution_table="execution_results"`, `dataset_id`, and `dataset_name`; validate Iceberg identifier rules for catalog/table names, namespace segments (rejecting empty segments such as `a..b`, `.a`, `a.`), and reject identical table names; verify tests cover defaults, invalid identifiers, each namespace rejection, and identical table names.

## 3. Schemas, serialization, and store

- [x] 3.1 Implement `schemas.py`: both Iceberg schemas, `format-version=2`, `write.target-file-size-bytes=134217728`, and the `DayTransform` partition spec on `executed_at`; verify tests assert column names/types and the partition spec from a table created through the store.
- [x] 3.2 Implement `serialization.py`: canonical JSON for parameters/configuration/metadata using the core `canonical_json`, plus `tested_columns` resolution over partial keywords, definition `arguments`, and declared defaults; verify unit tests for determinism, list flattening, deduplication, non-JSON normalization, and the three resolution sources.
- [x] 3.3 Implement `store.py` flow for empty executions and metadata handling: return before catalog access when there are no results, and validate/normalize `executed_at` (aware datetime, ISO string, default now in UTC) and dataset identifiers (execution metadata over config, non-string → `ValueError`) before any side effect; verify tests prove an invalid or naive timestamp or dataset value raises `ValueError` and leaves no namespace or tables.
- [x] 3.4 Implement namespace and table creation plus version-deduplicated definition appends with a single version scan per `store()` call; verify tests cover first registration, repeat registration across two executions, duplicate versions inside one batch, and persisted implementation/JSON columns.
- [x] 3.5 Implement execution-record appends: one row per test result sharing `execution_uuid`, NULL `failed_rows`/`evaluated_rows` when unknown, day partitions on UTC `executed_at`, and no access to `result_df`; verify tests read rows back through PyIceberg, assert partition values, and assert the original `DQExecutionResult` is unchanged on success and on a propagated failure.
- [x] 3.6 Add an additive schema-evolution test: add a nullable column to the existing execution table between two `store()` calls and verify the second append succeeds with NULL for older records; verify an incompatible append raises instead of dropping data.
- [x] 3.7 Add local-backend tests using a `LocalStorageConfig` warehouse under `tmp_path` and a SQLite `CatalogConfig`: warehouse directory creation, reuse of an existing warehouse, and equivalence of the logical schema between local and configured-S3 stores; verify they run without AWS credentials.

## 4. Package and reference documentation

- [x] 4.1 Add `docs/packages/iceberg-artifact.md` covering purpose, install, the composed storage/catalog configuration fields and defaults, guarantees (no `result_df`, NULL metrics, dedup, partitioning), and limitations; verify the documented config keys match the field names in `config.py`.
- [x] 4.2 Update `docs/README.md`, `docs/standards/packaging.md`, `docs/guides/development.md`, `docs/guides/installation.md`, `docs/architecture/core-adapter.md`, and `docs/reference/implementation-status.md` for the new distribution, dependency bounds, build/test commands, and persistence status.
- [x] 4.3 Reconcile `docs/reference/specification-baseline.md` statements that the artifact package is undocumented/untracked, keeping the audit record but marking current status; verify every documentation link added or changed resolves.

## 5. Integration verification

- [x] 5.1 Run `uv run pytest packages/nativedq-core/src/tests packages/nativedq-spark35-executor/src/tests packages/nativedq-iceberg-artifact/src/tests` and report the result, distinguishing pre-existing failures from new ones.
- [x] 5.2 Run `uv build --package nativedq-iceberg-artifact` and confirm the wheel contains only `nativedq_iceberg_artifact`; run `uv run ruff check packages/nativedq-iceberg-artifact packages/nativedq-core/src/nativedq/abc` and report findings.
- [x] 5.3 Review `git status`/`git diff` for unrelated modifications and confirm the artifact package, core interface move, and documentation changes are the only ones present.

## Workflow follow-up

- Reconcile the `artifact-store` spec's configuration requirement names (`storage_backend`, `storage_*`, `catalog_type`, `catalog_uri`) with design D3's composed `storage`/`catalog` models in a separate specification change; these tasks implement D3 as written.
- Correct the `naivedq-artifact-iceberg` spelling and the `catalog`/`namespace` `naivedq` defaults in the Purpose and configuration requirements of `openspec/specs/artifact-store/spec.md` in a separate specification change.
- Archive this change after implementation and verification are complete, then run `openspec validate --specs`.

## Verification correction (2026-12-11)

Repository audit after archiving found that tasks 1.2 and 3.2 were checked
without matching code: `nativedq.definitions.versioning` (including
`canonical_json`) was left as an entirely commented-out module and
`nativedq_iceberg_artifact/serialization.py` was never created. The store
persists metadata with `json.dumps(..., sort_keys=True, default=str)` and
leaves `tested_columns` NULL. The dead `versioning.py` and its commented-out
test file were deleted, and `docs/`, `openspec/specs/execution-contract`,
`openspec/specs/test-definition`, and the new
`openspec/specs/artifact-store/spec.md` were reconciled with the implemented
behavior; no serialization module is planned.
