# Specification baseline and repository audit

**Status:** proposed baseline for review. No source code was changed.

**Audited revision:** branch `docs/desloppification`, working tree including the
uncommitted `nativedq.definitions.versioning`, `DQTest.version`, and
`packages/nativedq-artifact-aws` changes. The audit describes what is present
and executable now, not what has been released.

**Verification:** `uv run pytest packages/nativedq-core/src/tests
packages/nativedq-spark35-executor/src/tests
packages/nativedq-artifact-aws/src/tests` — **165 passed** (70 core, 80 Spark
adapter, 15 artifact store), Python 3.12 workspace, Java 17.

**Current status (2026-12-11):** the audit below records the repository as it
was at the audited revision. The artifact package has since been replaced by
the tracked, documented distribution `nativedq-iceberg-artifact` (see the
[artifact package document](../packages/iceberg-artifact.md)), its interface
module was renamed from `dq_artificat.py` to `dq_artifact.py` and now accepts a
`DQDataset` alongside the execution result, the unused commented-out
`versioning.py` module and its test file were deleted (versioning lives in
`DQTest.version`; persistence uses plain sorted JSON, with no separate
serialization module), and the package is now listed in the workspace,
packaging, installation, development, architecture, and implementation-status
documents. `DQDataset` identity definitions, the per-row failure records, and
the `artifact-store` capability spec
(`openspec/specs/artifact-store/spec.md`) are also present. Current verification
gives **260 passed** (91 core, 95 Spark adapter, 74 artifact store). Current
verification command:

```bash
uv run pytest packages/nativedq-core/src/tests \
  packages/nativedq-spark35-executor/src/tests \
  packages/nativedq-iceberg-artifact/src/tests
```

The audit findings are retained below as history; where a finding is resolved,
the entry is marked. Findings not marked remain open.

## 1. Scope and method

The repository was inspected directly: package definitions, source, tests,
examples, existing documentation, and Git state. The OpenSpec baseline in
`openspec/specs/` describes verified behavior only. Capabilities that exist
only as intent, task briefs, or design notes are listed in this document and
were deliberately **not** turned into requirements.

## 2. Repository inventory

| Path | Distribution | Role | State |
| --- | --- | --- | --- |
| `packages/nativedq-core` | `nativedq` | Engine-independent core: test definitions, contracts, execution interfaces, result models, plugin loading, benchmark harness | Implemented |
| `packages/nativedq-spark35-executor` | `nativedq-executor-spark35` | PySpark 3.5 executor with three strategies | Implemented |
| `packages/nativedq-artifact-aws` | `nativedq-artifact-aws` | Iceberg artifact store for test versions and execution metrics | **Resolved:** now `packages/nativedq-iceberg-artifact` (`nativedq-iceberg-artifact`), tracked, documented, and tested |

Supporting material:

- `examples/odcs/` — runnable contract-driven Spark example.
- `docs/` — existing documentation (canonical per `AGENTS.md`).
- `openspec/` — spec-driven workflow configuration, capability specs,
  archived changes, and this baseline.
- `.agents/skills/` — OpenSpec agent skills, not project documentation.
- `agents/` — removed during the migration to OpenSpec; its task briefs and
  standards are superseded by `openspec/` artifacts.

Established public entry points:

- `nativedq` exports `dq_test` and `DQTest`.
- `nativedq.odcs` exports contract loading, resolution, execution, errors, and
  `SUPPORTED_ODCS_VERSION`.
- `nativedq.runtime.loaders` exposes `discover_executors()` and
  `load_executor(name, config)` over the `nativedq.executors` entry-point group.
- `nativedq_spark35_executor` exports `Spark35Executor` and
  `Spark35ExecutorConfig`.
- `nativedq_artifact_aws` exports `AwsArtifactStore` and
  `AwsArtifactStoreConfig`. **Resolved:** replaced by
  `nativedq_iceberg_artifact`, which exports `IcebergArtifactStore` and
  `IcebergArtifactStoreConfig`.

## 3. Actual execution flows

**Direct execution**

```text
@dq_test function
  → DQTest definition (name/description/target_engine/parameters/version)
  → DQTestCall (bound arguments + maximum_accepted_error_percentage)
  → DQExecutor implementation (configured with a dataframe)
  → strategy.execute(df, tests, resolve)
  → DQExecutionResult(test_results, result_df, metadata)
```

For Spark, `get_exprs()` invokes each definition with no arguments, calls its
function with the bound parameters, and returns a native Spark `Column`. The
bitmap strategies add failure columns; `resolve` performs one aggregation and
returns per-test metrics.

**Contract execution**

```text
ODCS YAML → apiVersion check → JSON Schema validation → model mapping
  → quality_rules() in document order
  → resolve_tests(): type/engine/implementation/id checks, import, argument checks
  → executor.run(tests=..., resolve=...)
  → DQExecutionResult + metadata["odcs"]
```

Resolution happens fully before execution. Unsupported or unresolvable rules
abort the run; they are never skipped.

**Persistence (caller-driven, not part of `run`)**

```text
DQExecutionResult + DQDataset → ArtifactStore.store(dataset, result)
  → validate metadata → ensure namespace/tables
  → append new test versions to test_versions
  → append one row per test result to execution_results (day-partitioned)
```

`result_df` is intentionally not persisted. No executor, strategy, or
`execute_contract` call invokes an artifact store.

## 4. Established architectural decisions

These are evidenced by code, tests, and existing docs and are treated as
constraints, not open choices.

1. The core is engine-independent; adapters depend on the core, never the
   reverse.
2. Tests use native engine expressions; there is no universal rule DSL.
3. A test definition is metadata plus a callable; an invocation is a bound call
   carrying its own threshold.
4. Executors are discovered through the `nativedq.executors` entry-point group;
   the core installs without an engine.
5. Results separate per-test metrics from row-level failure attribution, and
   `failed_rows` is not a failed-test count.
6. Spark failure attribution uses packed bitmap columns; `NULL` test results
   count as failures.
7. A test fails only when `failed_percentage > threshold` (equality passes).
8. ODCS is the external contract format; executable rules are ODCS `custom`
   rules with `engine: nativedq` that resolve to existing `@dq_test`
   definitions. Unsupported rules are rejected, never silently skipped.
9. Persistence is separate from execution and uses an open, queryable format
   (Iceberg); reporting and visualization are not part of the execution stack.
10. Python 3.12, pydantic v2, a `uv` workspace, and independently built
    distributions.

## 5. Verified capability status

### Implemented and verified

| Capability | Evidence |
| --- | --- |
| `@dq_test` definitions, metadata inference, parameter metadata | core definition tests |
| Argument binding, per-call threshold, defaults, error handling | core definition/runtime tests |
| Deterministic SHA-256 test version | definition tests, artifact tests |
| `DQExecutor`/`DQExecutionStrategy` contracts and result models | core source, Spark tests |
| Entry-point discovery, duplicate/unknown-name errors | `test_runtime_contract.py` |
| Spark 3.5 executor configuration and dataframe selection | configuration source, contract tests |
| Bitmap array/column and direct strategies | 80 adapter tests |
| NULL-as-failure bitmap semantics and bit mapping | bitmap/helper tests |
| Per-test status, percentage, failed/evaluated counts | strategy tests |
| Single-aggregation resolution (no row collection) | implementation review |
| ODCS v3.2.0 load, schema validation, version rejection | core contract tests |
| ODCS object/property rule collection and custom-rule resolution | resolver tests |
| ODCS argument/threshold validation and aggregated errors | resolver tests |
| ODCS execution attribution in `metadata["odcs"]` | core and Spark tests |
| Iceberg test-version and execution-metric persistence | 74 artifact-store tests |
| Dataset identity model (`DQDataset`) with deterministic UUID | `test_dq_dataset.py` |
| Per-row failure records with failure kind and rule identity | adapter failure-record tests |
| Iceberg schema evolution and append-only history | artifact tests |

### Partial

| Capability | What exists | What is missing |
| --- | --- | --- |
| Parameterized test execution | Binding, defaults, `functools.partial`, ODCS-supplied arguments | Executors call `test()` with no arguments; a plain definition with required parameters cannot run directly |
| Run-level results | `uuid`, `test_results`, `result_df`, free-form metadata | No run model, run configuration, summary, or lifecycle |
| Severity and dimension | Passed through from ODCS rules into result metadata | No core model or first-class result field; no enforcement or aggregation |
| Result persistence | Manual `ArtifactStore.store(dataset, result)` with Iceberg | No automatic invocation, no store discovery, no release |
| Test parameter typing | Annotations and defaults exposed | No annotation or default validation before engine execution |

### Experimental or internal

| Item | Assessment |
| --- | --- |
| `nativedq.benchmark` and `nativedq_spark35_executor.benchmark` | Internal harness, excluded from stable API; several modules are runnable only with the `benchmark` extra; contains dead/experimental code paths |
| `SparkExecutionResult` | Exists but is unused; executors return `DQExecutionResult` |
| KPI/query-method benchmark | Standalone script, not wired into package API or CI |

### Not implemented

The following appear as intentions in task briefs, glossary text, or docs and
are **not** implemented:

- Dataset bindings and test-to-dataset binding. (An identity-only `DQDataset`
  model exists; nothing binds tests or executions to a dataset registry.)
- Test suites and suite composition.
- Run configuration objects, execution modes, and run lifecycle management.
- Result scopes.
- CLI.
- Execution engines other than Spark 3.5.
- Artifact-store discovery or listing (no entry-point group exists).
- Materialized KPI tables or an API for historical KPI queries.
- Automatic artifact generation during execution.
- Reporting, dashboards, or alerting.

## 6. Tests and benchmarks

- 165 correctness tests, all passing.
- Core tests do not require Spark.
- Adapter tests start a local Spark session and set `PYSPARK_PYTHON` /
  `PYSPARK_DRIVER_PYTHON` to the running interpreter.
- Artifact tests use a local SQLite Iceberg catalog and file warehouse; they
  require no AWS credentials.
- Benchmarks exist in two forms (`pytest-benchmark` strategy benchmarks and a
  standalone KPI/inline-representation harness) but no benchmark results or
  baseline numbers are committed, and benchmarks are not part of CI.
- Linting/formatting are not a passing baseline; `docs/guides/development.md`
  records existing `ruff` and `black` findings.

## 7. Known limitations

1. `NULL` expression results are failures; tests cannot express
   "unknown/not applicable" separately.
2. Threshold comparison is strictly `>`; a threshold of `100` never fails.
   The core does not validate threshold range, while ODCS restricts it to
   `0..100`.
3. Test functions are invoked with bound keyword arguments only; positional-only
   parameters are rejected by ODCS and cannot be supplied through direct calls.
4. `target_engine` is advisory metadata; no executor enforces it.
5. `BitMapArrayStrategy` does not validate `bits_per_bitmap`; values `<= 0`
   fail at expression construction, and values above `63` are not rejected.
6. Failure-column name collisions (`_dq_violations`, `_dq_violations_{n}`) are
   not detected.
7. `DIRECT_RESOLVE` produces no row-level attribution.
8. Spark 3.5 is the only supported engine and PySpark range.
9. ODCS support is a narrow executable subset: only `type: custom` with
   `engine: nativedq`; library, text, and SQL rules are rejected. Column
   identity is never inferred from the enclosing property; arguments must be
   explicit `customProperties`.
10. ODCS validation is pinned to the schema shipped by
    `open-data-contract-standard` 3.2.x; only `v3.2.0` is accepted.
11. Engine errors abort the run; there is no per-rule error result.
12. Artifact persistence is manual, non-transactional across its two tables, and
    does not persist row-level failures.
13. The artifact store registers versions by scanning the version table once
    per distinct version, which scales poorly with large batches of tests.
14. S3/Glue (and S3-compatible) paths are untested; only a local SQLite catalog
    is exercised.
15. Test versions hash callable source text, so cosmetic edits (comments,
    formatting) can create a new version.

## 8. Technical debt

| ID | Debt | Location |
| --- | --- | --- |
| T1 | `dq_test_call_parameter.py` is empty; `DQTestCallParameter` is defined in `dq_test_call.py` | `nativedq/models/` |
| T2 | Module name misspelled `dq_artificat.py` for `ArtifactStore` | `nativedq/abc/` — **resolved:** renamed to `dq_artifact.py` |
| T3 | `SparkExecutionResult` subclass is unused | Spark `strategies/dq_execution_result.py` |
| T4 | No shared normalization layer; test versions hash `repr` of configuration while metadata uses `json.dumps(default=str)` | core `dq_test.py`, artifact `store.py`; the commented-out `versioning.py`/`canonical_json` draft was deleted as unnecessary |
| T5 | Threshold extraction and aggregation duplicated across three strategies | Spark strategies |
| T6 | `BitMapArrayStrategy` and `DirectResolveStrategy.execute` defaults differ from the ABC and from `BitMapColumnStrategy` | Spark strategies |
| T7 | `Spark35Executor.run` omits the `df` parameter declared by `DQExecutor.run` and is untyped | Spark `executor.py` |
| T8 | Artifact writes are not atomic; a failure can leave definitions without execution rows | artifact `store.py` |
| T9 | Version existence check performs one table scan per version | artifact `store.py` — **resolved:** one scan per `store()` call |
| T10 | Core `benchmark` extra omits `pyspark` although benchmark modules import it | `packages/nativedq-core/pyproject.toml` |
| T11 | `nativedq.benchmark.__init__` eagerly imports `requests` through the Discord notifier | core `benchmark/__init__.py` |
| T12 | No package document, index entry, workspace table entry, or test command for the artifact package | `docs/`, packaging standard — **resolved** |
| T13 | Static implementation-status table is not maintained by tests or tooling | `docs/reference/implementation-status.md` |
| T14 | Test suite triggers a Pydantic deprecation warning by reading `model_fields` from an instance | core `test_dq_test.py` |
| T15 | Benchmark harness contains unreachable/erroneous control flow (`raise` inside `finally`, undefined `e`) | Spark `benchmark/execution/inline_execution.py` |

## 9. Documentation versus implementation

These contradictions are reported, not fixed, because the task forbids source
changes and this baseline should not silently rewrite existing docs.

| ID | Documentation claim | Actual implementation |
| --- | --- | --- |
| D1 | `docs/architecture/overview.md` says "No artifact package exists in this repository yet" and lists artifact integration as not implemented | `packages/nativedq-artifact-aws` implements and tests an Iceberg store — **resolved:** overview now reports `nativedq-iceberg-artifact` |
| D2 | `docs/reference/implementation-status.md` reports "Artifact storage and result materialization: No" | Artifact storage is implemented; materialization/KPIs are not — **resolved:** status now reports Partial |
| D3 | `docs/architecture/overview.md` design-target record lists `scope`, `total_rows`, `run_ts`, `dataset_attributes` | Persisted schema uses `evaluated_rows`, `executed_at`, `tested_columns`; no scope or dataset attributes — **resolved:** overview now lists the implemented fields |
| D4 | Core/adapter/packaging docs say the `benchmark` extra adds `pyspark` | The core extra declares only `matplotlib` and `requests` |
| D5 | Installation/development/packaging docs describe two workspace members | There are three — **resolved:** docs list all three |
| D6 | `docs/glossary.md` shows `@dq_test(engine="spark")` | The decorator accepts `target_engine`, not `engine` |
| D7 | `docs/glossary.md` says the execution engine produces artifacts through a configured backend | Executors return results; persistence is a separate, manual `ArtifactStore.store()` call |
| D8 | Core docs describe `DQExecutor.run(df, tests, resolve)` | `Spark35Executor.run(tests, resolve)` omits `df`; contract execution relies on that |
| D9 | Core docs enumerate public APIs but omit the computed `DQTest.version` and `test_version()` | Both exist, are tested, and the artifact store depends on them |
| D10 | Documentation index and root README omit the artifact package and `docs/glossary.md` | Both files exist — **partially resolved:** the artifact package is indexed |
| D11 | Spark docs describe bitmap columns as "one per 63-bit chunk" | Chunk width is `bits_per_bitmap`, default 63 |
| D12 | `docs/guides/development.md` test command and repository layout omit the artifact package | Its tests exist and pass — **resolved** |

## 10. OpenSpec baseline coverage

| Capability spec | Covers |
| --- | --- |
| `openspec/specs/test-definition/spec.md` | Definitions, metadata, parameters, call binding, threshold carrier, deterministic versioning |
| `openspec/specs/execution-contract/spec.md` | Executor/strategy interfaces, result models, entry-point discovery, dataframe-less contract invocation |
| `openspec/specs/spark35-execution/spec.md` | Configuration, three strategies, bitmap encoding, NULL handling, thresholds, metrics, single-aggregation resolution, error propagation |
| `openspec/specs/odcs-contracts/spec.md` | Version pin, validation, rule collection, resolver rules, arguments/thresholds, execution, attribution, safety boundary |
| `openspec/specs/artifact-store/spec.md` | Store interface, AWS/Iceberg configuration, version and metric persistence, metadata handling, schema evolution, no `result_df` persistence |

Deliberately excluded from specs:

- Benchmark harness and reporting/notification code (internal, experimental).
- Unimplemented capabilities listed in §5 (datasets, suites, scopes, CLI, other
  engines, artifact discovery, KPI API).
- Existing documentation that contradicts code; those are tracked in §9.

Validation: `openspec validate --specs` passes for all five capabilities. The
validator emits advisory warnings that some requirement statements exceed 500
characters; these are kept intact deliberately to preserve exact field lists
and error conditions. No spec failed validation.

## 11. Guardrail traceability

| Product principle | Where preserved |
| --- | --- |
| Native engine syntax, no universal DSL | `test-definition` and `spark35-execution`; tests return native expressions |
| Execution happens where data lives | `spark35-execution` reads the configured DataFrame and never exports data |
| Minimize memory and data movement | `spark35-execution` requires one aggregation and no row collection; `artifact-store` forbids `result_df` persistence |
| Answer what failed, when and why | Per-test metrics plus `executed_at`, test version, tested columns, and metadata in `artifact-store` |
| Queryable row-level quality results | Bitmap `result_df` in `spark35-execution`; row-level results remain caller-managed and are not persisted |
| Open standards for portable metrics | ODCS v3.2.0 contracts; Iceberg tables |
| Reporting independent from execution | No reporting in any execution path; storage is an open table format |
| Minimize dependencies and infrastructure | Core depends on `jsonschema`, `open-data-contract-standard`, `pydantic`, `pyyaml`; engines/artifact backends are separate distributions |
| Avoid unnecessary abstractions | Baseline specs describe existing interfaces only; no new registry, DSL, or layer was introduced |

## 12. Phase 4 review findings

### Missing acceptance criteria

The baseline specs describe observable behavior, but these areas need explicit
acceptance criteria before they can be treated as guarantees:

1. **Artifact invocation contract.** Nothing defines who calls `store()`, when,
   or how failures are surfaced. The glossary currently implies automatic
   generation.
2. **Concurrency.** Concurrent `store()` calls and concurrent table creation are
   untested and unspecified.
3. **Artifact backend coverage.** Only a local SQLite catalog is tested; S3,
   Glue, MinIO/RustFS/Garage, credential chains, and retry behavior are not.
4. **Version stability semantics.** Whether comments/formatting should alter a
   version is a product decision, not merely an implementation detail.
5. **Performance guarantees.** "Single aggregation" and "no row collection" are
   structurally enforced for Spark resolution, but no performance thresholds or
   benchmark baselines exist. Bitmap storage cost scales with tests per row.
6. **Persistence schema version.** The Iceberg schema has no documented schema
   version or migration/compatibility policy.
7. **KPI definitions.** Weighted failure percentage, pass rate, and
   missing-count handling are described in task briefs but not implemented or
   specified.
8. **Ordering guarantees.** Contract order is specified for results, but
   artifact read order and partition pruning behavior are not.
9. **Error taxonomy.** Contract errors are specified; engine errors propagate
   opaquely and storage errors have no documented contract.

### Conflicting requirements and unresolved decisions

| ID | Conflict / decision needed | Consequence |
| --- | --- | --- |
| C1 | Core interface declares `run(df, tests, resolve)`; Spark implements `run(tests, resolve)` | A third-party executor written to the ABC cannot be driven by `execute_contract` without ignoring `df`; interface should be resolved before more adapters exist |
| C2 | Artifact design target fields differ from the implemented schema | Metrics consumers cannot rely on a stable record shape |
| C3 | Glossary implies automatic artifact generation; code requires an explicit `store()` call | Users may expect persistence that never happens |
| C4 | Core allows any threshold; ODCS restricts to `0..100` | Direct API calls can express thresholds with no documented semantics |
| C5 | Bitmap width is validated for columns but not arrays | Same logical configuration can fail differently per strategy |
| C6 | `DIRECT_RESOLVE` defaults `resolve=True`, others default `False` | A uniform `executor.run(tests)` call behaves differently by strategy |
| C7 | Artifact default catalog is `glue`, while only SQL catalogs are tested | Default configuration is unverified and may imply AWS usage |
| C8 | Artifact package exists but `docs/` and packaging inventory say otherwise | Release/install guidance is incomplete — **resolved** |

### Undocumented public interfaces

- `DQTest.version`.
- `nativedq.abc.dq_artificat.ArtifactStore` and `DQArtifactStoreConfig`.
- `AwsArtifactStore`, `AwsArtifactStoreConfig`, `catalog_config()`,
  `namespace_tuple`, and the table-name properties.
- The Iceberg schemas and persistence conventions (sorted-JSON metadata,
  version deduplication, NULL for unknown counts); `tested_columns` is declared
  but never populated.
- `SparkExecutionResult` (present but unused).
- `nativedq.execution` re-exports `DQExecutionStrategy` in addition to the
  documented result models.
- The `benchmark` extras' actual dependency sets.

### Decisions requested before further specification

1. Is persistence caller-driven, executor-driven, or run-pipeline-driven?
2. Is `df` part of the executor interface or owned exclusively by executor
   configuration?
3. Which fields form the canonical persisted metric record, and how is the
   schema versioned?
4. Should core validate thresholds to `0..100`, and should bitmap-width
   validation be uniform?
5. Should test versions ignore comments/formatting, or is any source change
   intentionally a new version?
6. Is artifact-store discovery required, and in which entry-point group?
7. Which artifact backends must be covered by acceptance tests (local, S3,
   Glue, S3-compatible)?
8. Are severity, dimension, and scope core concepts or ODCS pass-through
   metadata?

## 13. What this baseline does not do

- It does not implement any missing capability.
- It does not refactor or rename existing code or interfaces.
- It does not change defaults, schemas, or persisted formats.
- It does not repair the documentation contradictions in §9; those need their
  own reviewed change.
- It does not present task-brief intentions as existing behavior.

## 14. Reproduction

```bash
uv sync
uv run pytest packages/nativedq-core/src/tests \
  packages/nativedq-spark35-executor/src/tests \
  packages/nativedq-iceberg-artifact/src/tests
openspec validate --specs
uv run python examples/odcs/run_example.py   # requires Java 17
```
