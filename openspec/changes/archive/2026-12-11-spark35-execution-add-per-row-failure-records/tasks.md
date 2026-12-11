# Tasks

## 1. Core failure contract

- [x] 1.1 Add `packages/nativedq-core/src/nativedq/execution/dq_failure.py` with `FailureKind` (`NULL_RESULT`, `PREDICATE_FALSE`) and `DQFailureRecord` (`test_index`, `test_name`, `test_version`, `failure_kind`, optional `rule_id`, `location`, `severity`, `dimension`, `description`), export both from `nativedq.execution`, and verify with core tests covering serialized enum values and required/optional fields.
- [x] 1.2 Add `failures_df: T | None = None` to `DQExecutionResult` after `result_df` and verify core tests that it defaults to `None` and preserves a supplied engine-native frame without changing existing result behavior.
- [x] 1.3 Update `docs/packages/core.md` to document `FailureKind`, `DQFailureRecord`, and the optional `failures_df` field, and verify the documented import path matches `nativedq.execution`.

## 2. Spark failure record generation

- [x] 2.1 Add `emit_failure_records: bool = False` to `Spark35ExecutorConfig`, pass it to the bitmap strategies, and reject it in `DirectResolveStrategy` with `ValueError`; verify config tests cover the default and execution tests cover the `DIRECT_RESOLVE` rejection.
- [x] 2.2 Add a failure-frame helper under `.../strategies/helpers/` that builds one struct per failed test from the bitmap, derives `NULL_RESULT`/`PREDICATE_FALSE` from the test expression, compacts and explodes the array, and selects every source column plus the `_dq_`-prefixed record columns; verify unit tests cover null vs false, passing rows producing no record, multiple failures per row, preserved source values, and the zero-test empty frame.
- [x] 2.3 Populate ODCS rule identity (`rule_id`, `location`, `severity`, `dimension`, `description`) for `ContractDQTest` records and leave them null for plain `DQTest` definitions; verify an ODCS execution test asserts the record fields.
- [x] 2.4 Wire the helper into `BitMapArrayStrategy` and `BitMapColumnStrategy` so `failures_df` is populated only when enabled; verify tests assert `failures_df is None` by default, both strategies produce equivalent records, and `result_df`, bitmaps, metrics, and statuses are unchanged by enabling records.
- [x] 2.5 Update `docs/packages/executor-spark35.md`, `docs/reference/configuration.md`, `docs/guides/usage.md`, `docs/architecture/overview.md`, `docs/reference/odcs.md`, and `docs/reference/implementation-status.md` for the option, frame schema, cost, and limitations; verify each documented column and option matches the implementation.

## 3. Compatibility and integration verification

- [x] 3.1 Add an artifact-store test that `IcebergArtifactStore.store()` accepts a result whose `failures_df` is populated and still persists only definition and metric rows; verify no failure-frame data is read or written.
- [x] 3.2 Run `uv run pytest packages/nativedq-core/src/tests packages/nativedq-spark35-executor/src/tests packages/nativedq-iceberg-artifact/src/tests` and report the result, distinguishing pre-existing failures from new ones.
- [x] 3.3 Run `openspec validate add-per-row-failure-records --strict` and report any warnings or errors.
- [x] 3.4 Review `git status` and `git diff` for unrelated modifications and confirm the change touches only the core failure contract, Spark adapter, artifact compatibility test, and documentation.

## Workflow follow-up

- Archive the change after implementation and verification are complete.
- Run `openspec validate --specs` after archiving.
