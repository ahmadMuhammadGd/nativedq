# Design

## Context

See `proposal.md` for motivation. The requirements are fixed by
`openspec/specs/artifact-store/spec.md` (27 requirements) and are not restated
here.

Current state that shapes the approach:

- Core has `DQTest` with a computed `version` (`nativedq.definitions.versioning`)
  and `DQTestResult`/`DQExecutionResult` with `uuid`, `test_results`,
  `result_df`, and free-form `metadata`.
- `nativedq/abc/dq_artificat.py` exists but is untracked, unexported, has no
  `__init__.py` in `abc/`, and is imported nowhere.
- `packages/` contains only `nativedq-core` and `nativedq-spark35-executor`;
  nothing in the workspace depends on PyIceberg today. The development
  environment already resolves `pyiceberg 0.12.0` and `pyarrow 26.0.1`.
- The workspace is a `uv` virtual root with members `packages/*`, distributions
  built independently with `hatchling`, tests under `src/tests` per package.
- PyIceberg 0.12 exposes the APIs this design relies on: `load_catalog`,
  `Catalog.create_namespace_if_not_exists`, `Catalog.create_table_if_not_exists`,
  `Table.append`, `pyiceberg.schema.Schema/NestedField`,
  `pyiceberg.partitioning.PartitionSpec/PartitionField`, `DayTransform`, and
  `pyiceberg.io.pyarrow.PyArrowFileIO`. PyIceberg 0.12 pulls `fsspec` but not
  `pyarrow`, so `pyarrow` is an explicit dependency.

## Goals / Non-Goals

**Goals:**

- One place in core that defines the store contract; one distribution that
  implements it against Iceberg.
- Both backends (`s3`, `local`) drive the same table schemas, writer, and
  configuration validators, so switching backends changes only FileIO
  properties.
- All metadata validation happens before any catalog or table side effect.
- Tests exercise real Iceberg with a local SQLite catalog and local warehouse;
  no filesystem or catalog mocks, no AWS credentials.

**Non-Goals:**

- Changing `DQExecutor`/`DQExecutionStrategy`, `DQTest`, or `DQExecutionResult`.
- Automatic or executor-driven persistence, store discovery/entry points, KPI
  tables, or reporting.
- Concurrency control, cross-table transactions, and retry policy.
- Verifying real AWS S3, Glue, MinIO, or RustFS endpoints in CI.

## Decisions

### D1. Distribution and module layout

`packages/nativedq-iceberg-artifact` → distribution
`nativedq-iceberg-artifact`, import package `nativedq_iceberg_artifact`:

```text
src/nativedq_iceberg_artifact/
├── __init__.py        exports IcebergArtifactStore, IcebergArtifactStoreConfig
├── config.py          IcebergArtifactStoreConfig, catalog_config(), storage props
├── schemas.py         Iceberg Schema objects and table properties
├── serialization.py   canonical JSON, tested_columns resolution
└── store.py           IcebergArtifactStore.store()
```

Dependencies: `nativedq>=0.1,<0.2`, `pyiceberg>=0.12,<0.13`, `pyarrow>=15`.

Alternatives: name it `nativedq-artifact-aws` (the pre-baseline untracked
package and the catalog default implied by Glue) — rejected because the spec
requires S3-compatible *and* local backends, so the package name must describe
the table implementation, not the cloud vendor. Splitting S3 and LocalFS into
separate packages — rejected because the spec requires identical schemas and
one interface, and the only difference is FileIO properties.

The spec's Purpose line spells this package `naivedq-artifact-iceberg`. That is
a typographical defect in the spec text; this change does not rewrite the spec
(see Risks).

### D2. Core interface

Move `dq_artificat.py` to `nativedq/abc/dq_artifact.py`, keeping the exact class
names and signatures from the spec. No `abc/__init__.py` is added: the new
module follows the existing `nativedq.abc.dq_execute` import convention.
No re-export from `nativedq` or `nativedq.abc` is introduced — the spec only
requires the interface to exist in core and be free of storage dependencies.

The misspelled module is removed rather than aliased: it is untracked, absent
from `__all__`, and imported by nothing, so an alias would preserve a typo with
no consumer. This is the only breaking-looking change and is called out in the
proposal.

### D3. Configuration model

Use separate, composable configuration models for storage and catalog concerns.

The top-level `IcebergArtifactStoreConfig(DQArtifactStoreConfig)` SHALL compose these configurations:

```python
class IcebergArtifactStoreConfig(DQArtifactStoreConfig):
    storage: StorageConfig
    catalog: CatalogConfig
    namespace: str = "nativedq"
    test_table: str = "test_versions"
    execution_table: str = "execution_results"
    dataset_id: str | None = None
    dataset_name: str | None = None
```

#### Storage configuration

Define backend-specific storage configuration models behind a common interface.

Initially supported backends:

| Configuration | Type / default | Notes |
|---|---|---|
| `backend` | `Literal["s3"] = "s3"` | S3-compatible storage, including AWS S3, MinIO, and RustFS. |
| `warehouse` | `str`, required | S3 warehouse URI. |
| `endpoint` | `str \| None` | Custom S3-compatible endpoint. |
| `region` | `str \| None` | Storage region. |
| `access_key_id` | `str \| None` | Optional explicit credentials. |
| `secret_access_key` | `str \| None` | Optional explicit credentials. |
| `session_token` | `str \| None` | Optional session credentials. |
| `path_style_access` | `bool \| None` | S3 addressing configuration. |
| `properties` | `dict[str, str]` | Additional FileIO properties. |

Local filesystem storage SHALL have its own configuration model:

| Configuration | Type / default | Notes |
|---|---|---|
| `backend` | `Literal["local"] = "local"` | Local filesystem backend. |
| `warehouse` | `str`, required | Local filesystem path. |
| `properties` | `dict[str, str]` | Additional FileIO properties, where supported. |

`StorageConfig` SHALL be a discriminated union of the supported backend configurations.

The configuration architecture SHALL allow future storage providers, such as GCP GCS and Azure Blob Storage, to introduce their own configuration models without modifying existing backend models or the top-level configuration structure.

Do not implement speculative storage backends.

#### Catalog configuration

Define an independent `CatalogConfig` model:

| Field | Type / default | Notes |
|---|---|---|
| `name` | `str = "nativedq"` | Catalog name. |
| `type` | `str`, required | PyIceberg catalog type, e.g. `sql`, `rest`, `glue`. |
| `uri` | `str \| None` | Catalog connection URI, e.g. `sqlite:////abs/catalog.db`. |
| `properties` | `dict[str, str]` | Additional catalog properties passed to `load_catalog`. |

Catalog configuration SHALL NOT contain storage-provider-specific settings.

#### Configuration translation

Storage and catalog configuration SHALL be translated independently into the properties expected by the pinned PyIceberg version.

Catalog initialization SHALL use:

```python
pyiceberg.catalog.load_catalog(
    config.catalog.name,
    **catalog_properties,
)
```

The catalog properties SHALL include:

1. Catalog type.
2. Warehouse location.
3. Catalog URI, when provided.
4. Additional catalog properties.
5. The selected storage backend's FileIO implementation and properties.

The selected storage backend SHALL be responsible for producing its FileIO configuration, including `py-io-impl` and backend-specific properties where required.

Explicit user-provided properties SHALL take precedence over generated defaults within their respective configuration boundaries.

#### Backend extensibility

- Backend selection SHALL use a clear internal mapping or registration mechanism.
- Each backend SHALL own its configuration validation and FileIO property translation.
- S3 SHALL support AWS S3 and S3-compatible providers without separate provider-specific implementations.
- LocalFS SHALL support local development, experimentation, and testing.
- Future providers SHALL be addable through new configuration models and backend implementations.
- Adding a storage backend SHALL NOT require changes to the core `ArtifactStore` interface.
- Catalog selection SHALL remain independent of storage backend selection.

#### Validation

Configuration validation SHALL raise Pydantic `ValidationError` for invalid configurations.

- Storage warehouse values SHALL be non-empty.
- Warehouse URI validation SHALL be delegated to the selected backend.
- Unsupported storage backends SHALL produce a clear validation error.
- Catalog names and table names SHALL follow Iceberg's identifier rules.
- Namespace segments SHALL follow the same identifier rules.
- Empty namespace segments SHALL be rejected (`a..b`, `.a`, and `a.` are invalid).
- `test_table` and `execution_table` SHALL differ.
- Backend-specific validation SHALL be implemented by the corresponding configuration model.

#### Alternatives considered

**Single flat configuration model:** Rejected because it mixes catalog concerns with provider-specific storage settings and makes future backend support increasingly difficult.

**Separate artifact-store implementations per provider:** Rejected because storage providers should share the same Iceberg persistence implementation.

**Separate storage and catalog configuration models:** Selected because object storage and catalog management are independent concerns, and each can evolve without changing the other's public configuration.

### D4. Schemas

Both tables are created with `format-version: 2` and
`write.target-file-size-bytes: 134217728` (128 MiB), matching the spec.
All columns are optional at the Iceberg level except the identity columns, which
are `required=True`; nullable metric columns are required to hold the spec's
NULL-not-zero rule.

`test_versions`: `test_version` (string, required), `test_name` (string),
`description`, `target_engine`, `implementation`, `parameters` (string, canonical
JSON), `configuration` (string, canonical JSON), `registered_at`
(`TimestamptzType`).

`execution_results`: `execution_uuid` (uuid, required), `dataset_id`,
`dataset_name`, `test_version` (required), `test_name`, `tested_columns`
(`ListType(StringType)`), `target_engine`, `executed_at` (`TimestamptzType`,
required), `status`, `failed_percentage` (double), `failed_rows` (long),
`evaluated_rows` (long), `metadata` (string, canonical JSON).

Partitioning: `PartitionSpec(PartitionField(source_id=executed_at_id,
field_id=1000, transform=DayTransform(), name="executed_at_day"))`.

Alternatives: `TimestampType` (without zone) — rejected because the spec
requires UTC normalization and day partitions must be unambiguous across
writers; `TimestamptzType` stores the instant and the transform operates in UTC
when values are written as UTC.

### D5. Writer flow and ordering

`store(results)` performs, in this order:

1. If `results.test_results` is empty, return before touching the catalog
   (spec: no namespace or tables may be created).
2. Validate and normalize metadata: `executed_at`, `dataset_id`,
   `dataset_name`. Any `ValueError`/invalid timestamp raises here, before side
   effects (spec: invalid timestamp creates nothing).
3. Build definition records for each distinct `test.version` in the batch plus
   execution records, one per test result, all sharing `results.uuid`.
4. Load the catalog, create the namespace if missing, create both tables if
   missing.
5. Read the set of already-registered `test_version` values from the version
   table with **one** `scan(selected_fields=("test_version",))` for the whole
   batch, filter the batch to unregistered versions, and append them.
6. Append the execution records.

One scan per `store()` call rather than one per version address the known
scaling issue in the baseline (T9); per-row existence checks via `ToArrow` are
still avoided, and no data-frame contents are collected.

Alternatives: `merge`/`upsert` on `test_versions` — rejected because Iceberg's
merge requires the `pyiceberg` write path plus equality/overwrite semantics that
the spec does not define, and the batch is small.

### D6. Metadata resolution

- `executed_at`: accept `datetime` (must be timezone-aware; naive →
  `ValueError`) or non-empty `str` parsed with `datetime.fromisoformat`
  (accepting a trailing `Z`); other types or unparsable strings → `ValueError`.
  Absent → `datetime.now(timezone.utc)`. Normalize with
  `astimezone(timezone.utc)`.
- `dataset_id` / `dataset_name`: execution metadata wins over config; values
  that are present but not `str` raise `ValueError`; absent in both → `NULL`.

### D7. Serialization

`parameters` (from `test.test_parameters`), `configuration` (from the `DQTest`
model fields such as `name`, `description`, `target_engine`, and subclass fields
like `arguments`, `severity`, `dimension`), and execution `metadata` are
serialized with `json.dumps(..., sort_keys=True, separators=(",", ":"),
ensure_ascii=False)`.

To keep artifact serialization consistent with how `test_version` hashes the
same values (and to remove the duplication flagged as T4), core gains one public
function `canonical_json(value)` in `nativedq.definitions.versioning`. It
is the existing private `_canonical_json` implementation, re-exported; the
versioning module calls it internally so hashes are unchanged. The artifact
package imports it. Non-JSON values normalize to
`{"__type__": ..., "repr": ...}`, so serialization is deterministic and never
crashes on callables or engine objects.

Alternative: a local serializer in the artifact package — rejected because it
would duplicate normalization with subtly different fallbacks, which is exactly
the divergence T4 records.

### D8. `tested_columns` extraction

Recognized parameter names: `column`, `columns`, `column_name`, `column_names`.

For each test definition, resolve values per recognized name in precedence
order:

1. keywords bound through `functools.partial` on `test.func`,
2. definition-carried `arguments` (e.g. `ContractDQTest.arguments`),
3. declared defaults from `DQTest.test_parameters`.

`functools.partial` bindings are read by unwrapping nested `partial`s and
merging keywords with the outermost winning. List/tuple/set values are flattened
one level; only `str` values are kept; results are deduplicated preserving first
appearance over recognized names in signature order. Column names are not
validated against the data source — the store never inspects data.

Alternative: introspect bound `DQTestCall` objects — not possible, because a
`DQTestResult` carries the definition, not the call.

### D9. No `result_df`, no mutation

`store()` reads `test_results`, `uuid`, and `metadata` only. It never accesses,
serializes, collects, or converts `result_df`, and it builds new dataclasses/rows
instead of editing the pydantic models, so `DQExecutionResult` is unchanged on
success and on failure.

### D10. Errors

Configuration problems raise pydantic `ValidationError`. Invalid execution
metadata raises `ValueError` with the offending field named. PyIceberg/catalog
errors (missing table, schema mismatch, I/O) propagate unchanged so callers see
the underlying cause; no broad `except` is added. Definition and execution
appends are separate commits, so a failure between them can leave definitions
without execution rows; this is documented as a known limitation, matching the
spec's "propagate the error" requirement rather than inventing transactions.

### D11. Tests

`packages/nativedq-iceberg-artifact/src/tests/` with a shared fixture that
builds an `IcebergArtifactStoreConfig` with composed models:

```python
IcebergArtifactStoreConfig(
    storage=LocalStorageConfig(warehouse=str(tmp_path / "warehouse")),
    catalog=CatalogConfig(type="sql", uri=f"sqlite:///{tmp_path}/catalog.db"),
)
```

plus a small `DQExecutionResult` factory using real `DQTest` definitions.

Coverage: config defaults and every validation branch; `catalog_config()`
property mapping for s3 and local; canonical JSON determinism; `tested_columns`
for partial/arguments/defaults; `executed_at` missing/aware/string/naive/invalid;
dataset precedence and type errors; empty execution creates nothing; namespace
and table creation with format version 2, target file size, and day partition
spec; definition dedup across two stores and within one batch; one execution row
per test result with shared `execution_uuid`; NULL metrics; additive schema
evolution; local warehouse directory creation and reuse; `result_df` never
written and result object unchanged; backend-independent logical schema.

Real-endpoint S3/Glue/MinIO/RustFS tests stay out; only property construction is
asserted.

### D12. Documentation and packaging

- New `docs/packages/iceberg-artifact.md` (purpose, install, config table,
  guarantees, limitations).
- Update `docs/README.md` index, `docs/architecture/core-adapter.md`,
  `docs/standards/packaging.md` (workspace/additions, extras, build commands),
  `docs/guides/development.md` (layout and test command),
  `docs/guides/installation.md` (install command),
  `docs/reference/implementation-status.md` (persistence rows),
  `docs/packages/core.md` (interface export, remove "no persistence layer"
  limitation), and `docs/reference/specification-baseline.md` where it claims
  the package is undocumented (leave audit history intact; mark status).

## Risks / Trade-offs

- **Spec Purpose names `naivedq-artifact-iceberg`** → the implementation uses
  `nativedq-iceberg-artifact`; the typo is listed as a follow-up doc fix rather
  than silently rewriting the authoritative spec in this change.
- **No transaction across the two tables** → documented limitation; ordering
  (definitions first) keeps execution rows from referencing unregistered
  versions, which is the safer half of the failure window.
- **S3/Glue/MinIO/RustFS are unverified against live endpoints** → configuration
  is unit-tested and the mapping is asserted; real-endpoint tests require
  credentials/containers and are listed as remaining verification.
- **`timestamptz` + `DayTransform` assumes all writers normalize to UTC** → the
  store normalizes and rejects naive timestamps; external writers are out of
  scope.
- **`canonical_json` becomes core public API** → it is a rename/export of an
  existing implementation with no behavior change, and `test_version` output is
  covered by existing versioning tests.
- **`tested_columns` is heuristic** by spec (recognized parameter names) →
  unrecognized names yield an empty list rather than a guess; documented.

## Migration Plan

No persisted artifact exists yet, so there is no data migration. Deployment is
`uv sync` (workspace member added), then `uv build --package
nativedq-iceberg-artifact` for release. Rollback is removing the new
distribution and restoring `dq_artificat.py`; no core behavior depends on the
store.

## Open Questions

None blocking. Deferred decisions that do not change this plan: whether store
discovery needs an entry-point group, whether definition and execution appends
should become transactional, and whether S3-compatible endpoints warrant a
container-based integration suite.
