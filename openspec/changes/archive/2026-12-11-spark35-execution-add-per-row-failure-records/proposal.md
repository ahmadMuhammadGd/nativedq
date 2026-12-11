# Proposal

## Why

DQT currently answers *which row failed which test* only through packed bitmap
columns (`_dq_violations`), while `DQTestResult` carries aggregate counts. A
consumer who asks *why* a specific row failed must decode bits by hand, look the
index up in `metadata["test_indexes"]`, and mentally re-apply the test's Python
expression. The bitmap also collapses `NULL` results and false predicates into
the same bit, so the most common cause of a failure — missing data — cannot be
distinguished from a violated condition. This falls short of the project goal to
"identify failed rows and determine what failed, when, and why."

## What Changes

- Add an engine-independent failure record contract in core: `FailureKind`
  (`NULL_RESULT`, `PREDICATE_FALSE`) and `DQFailureRecord` describing the
  non-row attributes of one failed (row, test) pair (`test_index`,
  `test_name`, `test_version`, `failure_kind`, and optional ODCS rule identity).
- Extend `DQExecutionResult[T]` with an optional `failures_df: T | None = None`
  field holding a long-form, engine-native failure frame. It defaults to
  `None`, so existing constructors and adapters are unaffected.
- Add opt-in failure-record generation to the Spark 3.5 adapter:
  `Spark35ExecutorConfig.emit_failure_records` (default `False`). When enabled,
  `BITMAP_ARRAY` and `BITMAP_COLUMN` return a `failures_df` with one row per
  failed (source row, test) pair, carrying all original row columns plus the
  record attributes. Records are derived from the already-computed failure
  bitmap without collecting row data to the driver and without reading the
  source a second time.
- Distinguish `NULL_RESULT` from `PREDICATE_FALSE` per failure, so missing data
  and violated predicates are no longer indistinguishable.
- Reject `emit_failure_records=True` with `DIRECT_RESOLVE`, which produces no
  row attribution, instead of silently returning no records.
- Document the new field, config option, record schema, cost, and limitations;
  update the implementation-status and usage documentation.

Assumptions recorded for review:

- "Why" in this change means the failing rule identity plus whether the test
  expression was `NULL` or `False`, alongside the row's original values. It does
  **not** attempt to synthesize expected/actual values; native expressions do
  not expose them, and doing so would require a DQT-specific expression or
  return contract, which the architecture forbids.
- Failure records are in-memory and caller-managed. Persisting them is left to
  the artifact layer and is explicitly out of scope; the Iceberg store continues
  to persist metrics only.

## Capabilities

### New Capabilities

None. The behavior extends the existing execution and Spark execution contracts
rather than introducing a new capability boundary.

### Modified Capabilities

- `execution-contract`: `DQExecutionResult` gains the optional `failures_df`
  field, and core gains the `FailureKind` and `DQFailureRecord` contract models.
- `spark35-execution`: the executor configuration gains
  `emit_failure_records`, and the bitmap strategies gain the requirement to
  produce a long-form failure frame when it is enabled.

## Impact

- **Code**: `packages/nativedq-core/src/nativedq/execution/` (new failure
  models, `DQExecutionResult` field, package exports);
  `packages/nativedq-spark35-executor/src/nativedq_spark35_executor/`
  (config flag, a failure-frame helper, bitmap strategy changes).
- **Public interfaces**: `DQExecutionResult` gains a backward-compatible
  optional field. New public core names `FailureKind`, `DQFailureRecord`, and
  the Spark config option. No existing field, default, or signature changes.
- **Dependencies**: none added.
- **Persisted schema**: none. `failures_df` is not persisted; the Iceberg
  artifact store is unchanged.
- **Performance**: unchanged by default. Enabling records adds one derived
  projection/explode over the result frame and can expand one source row into
  multiple failure rows; this is documented and opt-in.
- **Out of scope**: persisted failed-row artifacts, expected/actual value
  synthesis, test-function return contract changes, non-bitmap strategies, and
  non-Spark adapters.
