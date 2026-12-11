# Design

## Context

See `proposal.md` for motivation. Current state that shapes the approach:

- `DQExecutionResult[T]` has `uuid`, `test_results`, `result_df`, and `metadata`;
  `result_df` is the input frame plus `_dq_violations` bitmap columns.
- `build_bitmap()` sets a bit when `expr.isNull() | ~expr`, so `NULL` and
  `False` are indistinguishable after execution.
- Strategy `resolve()` computes metrics from one aggregation and never collects
  rows; row-level data stays in `result_df`.
- `get_exprs(tests)` returns the native `Column` for each test, and bitmap
  strategies already hold both the expressions and the test definitions during
  `execute()`.
- `ContractDQTest` carries `contract_rule_id`, `location`, `severity`,
  `dimension`, and `contract_rule_description`; a plain `DQTest` has `name`,
  `description`, and computed `version`.
- The Iceberg artifact store intentionally persists only definitions and
  per-test metrics; `result_df` is never read or written.

The constraints that drive the design are in `AGENTS.md`: no row collection,
no source re-read, no DSL or extra execution layer, engine-independent core,
and no unrequested persistence.

## Goals / Non-Goals

**Goals:**

- Give every failed (source row, test) pair a queryable record that identifies
  the test/rule and distinguishes `NULL_RESULT` from `PREDICATE_FALSE`.
- Keep the source row's original values next to the failure, so the record is
  self-contained for a human or SQL consumer.
- Preserve the existing default path: no new cost, no changed columns, no
  changed metrics when the feature is off.
- Keep the failure record contract engine-independent while constructing it
  with native Spark expressions.

**Non-Goals:**

- Expected/actual values, custom reason strings, or a richer test return
  contract. Native expressions do not expose them, and adding them would create
  a DQT-specific rule/return language.
- Persisting failure records, schema changes to the artifact store, or
  automatic storage invocation.
- Failure records for `DIRECT_RESOLVE` or for non-Spark executors.
- Deduplicating rows that fail the same test for different reasons; one record
  is produced per failed (row, test) pair.

## Decisions

### D1. Core owns the logical record contract

Add `packages/nativedq-core/src/nativedq/execution/dq_failure.py`:

```python
class FailureKind(str, Enum):
    NULL_RESULT = "NULL_RESULT"
    PREDICATE_FALSE = "PREDICATE_FALSE"

class DQFailureRecord(BaseModel):
    test_index: int
    test_name: str
    test_version: str
    failure_kind: FailureKind
    rule_id: str | None = None
    location: str | None = None
    severity: str | None = None
    dimension: str | None = None
    description: str | None = None
```

Export both from `nativedq.execution`. The record deliberately omits row values;
the engine-native failure frame carries them. A string-valued enum keeps the
serialized form stable across engines and artifact formats.

Alternatives: a plain string field — rejected because typo-prone and harder for
other executors to share; an engine-specific enum in the Spark package —
rejected because the failure kind is not Spark-specific.

### D2. `DQExecutionResult` gains an optional `failures_df`

Add `failures_df: T | None = None` after `result_df`. This mirrors `result_df`
as an engine-native artifact, keeps `DQExecutionResult` generic, and defaults to
`None`, so existing adapters, constructors, and tests remain valid. The artifact
store continues to ignore it.

Alternatives: add a failure array column to `result_df` — rejected because it is
not directly queryable as a record set and duplicates metadata on every source
row; add a strategy-only method — rejected because contract execution and
callers would need strategy-specific knowledge; add a portable list of records
with row values — rejected because it would require collecting row data to the
driver.

### D3. Failure records are opt-in per execution

Add `emit_failure_records: bool = False` to `Spark35ExecutorConfig` and pass it
to the bitmap strategies. Off by default: the long-form frame can expand a row
into many records and adds a projection, so existing users keep today's exact
cost and columns.

Alternatives: always emit — rejected because it changes memory/IO behavior for
every run; emit only when `resolve=True` — rejected because `resolve` is about
metrics, not row detail, and bitmap strategies can emit records without
resolution.

### D4. Derive failure kind from the bitmap plus one native projection

Within `execute()`, when records are enabled:

1. Build `result_df` with the existing bitmap column(s) exactly as today.
2. Build one struct expression per test. The failure flag comes from the
   already-computed bitmap (`shiftRight(...).bitwiseAND(1) == 1`). The kind uses
   the test's existing `Column`: `when(expr.isNull(), NULL_RESULT).otherwise(PREDICATE_FALSE)`.
3. Wrap each struct in `when(failed, struct(...))`, combine with
   `F.array(...)`, compact nulls with `F.array_compact`, and `explode` into the
   long-form frame.

`expr.isNull()` causes one additional evaluation of each test expression when
records are enabled. That cost is accepted because the feature is opt-in, the
work happens in a derived projection over `result_df` (no source re-read), and
avoiding it would require either materializing one temporary column per test or
changing the bitmap to two bits per test.

Alternatives: store a second "null bitmap" during `execute` — same evaluation
cost and an extra column; change the bitmap layout to two bits per test —
rejected because it silently changes the documented bit mapping and doubles the
default failure-column size; re-evaluate the full test expression in a separate
job — rejected because it is more work than one projection.

### D5. Long-form frame shape and metadata mapping

The frame selects all source columns from the input `df` (captured before the
bitmap column is added) and the record attributes as `_dq_`-prefixed columns to
match the existing `_dq_violations` convention and reduce collision risk:

```
<every source column>,
_dq_test_index: int,
_dq_test_name: string,
_dq_test_version: string,
_dq_failure_kind: string,
_dq_rule_id: string | null,
_dq_rule_location: string | null,
_dq_severity: string | null,
_dq_dimension: string | null,
_dq_description: string | null
```

Identity values are inlined as literals in each struct rather than joined from a
metadata frame. Failure records are sparse (one per failed pair), so duplication
is bounded by failures, and inlining avoids a join, shuffle, or extra scan.
`description` resolves to `contract_rule_description` for `ContractDQTest`, then
the test `description`; missing values become null.

Alternatives: broadcast-join a small metadata DataFrame — rejected as extra
plan complexity for little gain; store only `test_index` and join in the
caller — rejected because it makes the record less self-describing.

Naming collision risk remains for a source column already named `_dq_*`; this is
an existing limitation of the bitmap column names and is documented rather than
solved here.

### D6. Direct resolve rejects the option

`DirectResolveStrategy` has no bitmap and cannot attribute failures to rows.
When `emit_failure_records=True`, `execute()` raises `ValueError` before running
the aggregation. This follows the existing pattern of rejecting
`resolve=False` rather than silently returning nothing.

Alternatives: ignore the flag and return `None` — rejected because the user
asked for records and would receive no signal; compute records from expressions
without a bitmap — rejected because it adds a second failure path and evaluation
to a strategy whose purpose is aggregate-only resolution.

### D7. No changes to the default failure representation or metrics

The bitmap columns, bit mapping, `NULL`-as-failure semantics, `resolve()`
aggregation, thresholds, and `metadata["test_indexes"]` stay unchanged.
`result_df` is returned exactly as it is today; `failures_df` is an additional
derived frame. This keeps existing tests, docs, and consumers compatible.

### D8. Empty tests

With no tests, the frame has the source columns and typed-null record columns
and zero rows. The implementation uses an explicitly typed empty struct array
(or an empty selection with cast nulls) rather than `F.array()` to avoid an
untyped empty-array analysis error.

### D9. Tests

Core tests:

- `FailureKind` values serialize as the documented strings.
- `DQFailureRecord` accepts required fields and defaults optional ones.
- `DQExecutionResult` defaults `failures_df` to `None` and preserves a supplied
  frame.

Spark tests (`packages/nativedq-spark35-executor/src/tests/`):

- Disabled by default: `failures_df is None` and `result_df` is unchanged.
- A row failing two tests yields two records; a passing row yields none.
- Every source column and value is present in each record.
- A `NULL` result yields `NULL_RESULT`; a false predicate yields
  `PREDICATE_FALSE`.
- An ODCS-resolved test carries rule id, location, severity, and dimension.
- No tests yields a zero-row frame with the expected columns.
- `DIRECT_RESOLVE` with the option raises `ValueError`.
- `BITMAP_COLUMN` behaves the same as `BITMAP_ARRAY`.
- Metrics and bitmaps are identical whether records are enabled or not.

Artifact compatibility test: `IcebergArtifactStore.store()` accepts a result
whose `failures_df` is populated and still persists only definitions and
metrics.

### D10. Documentation

Update `docs/packages/executor-spark35.md` (option, frame schema, cost,
limitations), `docs/reference/configuration.md` (option table),
`docs/guides/usage.md` (example and record columns),
`docs/architecture/overview.md` (execution model and result contract),
`docs/reference/implementation-status.md` (failure identification status),
`docs/packages/core.md` (new models and result field), and
`docs/reference/odcs.md` (rule identity in failure records). Keep the artifact
document's "row-level failures are not persisted" limitation accurate.

## Risks / Trade-offs

- **Extra expression evaluation when enabled** → opt-in, one derived projection
  over `result_df`, no source re-read, no driver collection; documented.
- **Row explosion** → one record per failed (row, test); a row failing many
  tests produces many rows. Opt-in and documented; callers can filter/aggregate
  before collecting.
- **Failure kind is inferred, not declared** → `NULL_RESULT` vs
  `PREDICATE_FALSE` is exact for boolean expressions, but a test cannot supply a
  custom explanation. Documented as a limitation; a richer return contract is a
  separate decision.
- **Column name collisions** → generated columns use the existing `_dq_` prefix;
  a source column already using those names remains unsupported, matching the
  current `_dq_violations` limitation.
- **`DIRECT_RESOLVE` cannot emit records** → explicit `ValueError`, not a silent
  empty result.
- **Non-Spark executors do not implement the field** → `failures_df` defaults to
  `None`; the core contract is optional.

## Migration Plan

No migration required. The new result field defaults to `None`, the config flag
defaults to `False`, and persisted artifacts and table schemas are untouched.
Rollback is reverting the additive core model, config field, and Spark helper;
existing behavior is unaffected while the feature is off.

## Open Questions

None blocking. Deferred: whether failure records should be persistable through
the artifact layer, and whether tests should be allowed to return explicit
reason metadata. Both would change the persisted format or the test contract and
therefore need their own change.
