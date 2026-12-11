# spark35-execution Specification

## Purpose

Execute DQT test definitions against PySpark 3.5 DataFrames without moving
data out of Spark. The adapter compiles each test into a native Spark
expression, optionally records row-level failure attribution in bitmap
columns, and resolves per-test metrics.

Verified against `packages/nativedq-spark35-executor/src/nativedq_spark35_executor/`
and the tests under `packages/nativedq-spark35-executor/src/tests/`.

## Requirements

### Requirement: Executor configuration and dataframe selection

`Spark35ExecutorConfig` SHALL provide `strategy` (default `BITMAP_ARRAY`),
`use_existing_spark_session` (default `True`), `df`, `app_name`, `path`,
`format`, `config` (a list of key/value pairs), and `bits_per_bitmap`
(default `63`).

In existing-session mode (`use_existing_spark_session=True`), a missing `df`
SHALL raise `ValueError`. In new-session mode, missing `app_name`, `path`, or
`format` SHALL raise `ValueError`; the executor SHALL build a Spark session with
the application name and configuration pairs, then read
`format(path)` through `spark.read`.

The strategy SHALL be one of the `Spark35ExecutorStrategies` values; other
values SHALL be rejected during configuration validation.

#### Scenario: Existing dataframe is used by default

- **WHEN** a config is created with `df=source_df` and no other options
- **THEN** execution runs against `source_df`

#### Scenario: Missing dataframe is rejected

- **WHEN** existing-session mode is active and `df` is `None`
- **THEN** obtaining the dataframe raises `ValueError`

#### Scenario: New Spark session loads a path

- **WHEN** `use_existing_spark_session=False` with `app_name`, `path`, and `format`
- **THEN** the executor creates/obtains a session and reads the specified data source

#### Scenario: New-session options are required

- **WHEN** new-session mode lacks `app_name`, `path`, or `format`
- **THEN** obtaining the dataframe raises `ValueError`

### Requirement: Strategy selection and failure representation

The adapter SHALL provide three strategies:

| Strategy | Failure representation on `result_df` |
| --- | --- |
| `BITMAP_ARRAY` (default) | one `_dq_violations` array of long bitmaps |
| `BITMAP_COLUMN` | `_dq_violations_0`, `_dq_violations_1`, ... (one per bitmap chunk) |
| `DIRECT_RESOLVE` | none; `result_df` is the input DataFrame |

Bitmap strategies SHALL preserve every input row and column and add their
failure representation. With no tests, `BITMAP_ARRAY` SHALL add an empty array
column and `BITMAP_COLUMN` SHALL add no column. `DIRECT_RESOLVE` SHALL require
`resolve=True` and SHALL raise `ValueError` when `resolve=False`.

Every strategy SHALL record `metadata["test_indexes"]` mapping each test index
to its resolved test name.

#### Scenario: Bitmap array output

- **WHEN** two tests execute with `BITMAP_ARRAY`
- **THEN** `result_df` contains `_dq_violations` with one long per bitmap chunk

#### Scenario: Bitmap column output

- **WHEN** tests exceed `bits_per_bitmap` with `BITMAP_COLUMN`
- **THEN** one `_dq_violations_{n}` column is added per chunk

#### Scenario: Direct resolve keeps the input frame

- **WHEN** `DIRECT_RESOLVE` executes with `resolve=True`
- **THEN** `result_df` is the input DataFrame and contains no failure column

#### Scenario: Direct resolve rejects skipped resolution

- **WHEN** `DIRECT_RESOLVE` executes with `resolve=False`
- **THEN** it raises `ValueError`

#### Scenario: Metadata maps indexes to names

- **WHEN** any strategy executes two tests named `first` and `second`
- **THEN** `metadata["test_indexes"]` is `{0: "first", 1: "second"}`

### Requirement: Bitmap encoding and NULL handling

Test index `i` SHALL map to bitmap index `i // bits_per_bitmap` and bit index
`i % bits_per_bitmap`. A bit SHALL be set when the test expression evaluates to
`NULL` or `False`, and SHALL remain clear when it evaluates to `True`.
`NULL` SHALL therefore count as a failure.

`BitMapColumnStrategy` SHALL reject `bits_per_bitmap` outside `1..63`.
`BitMapArrayStrategy` SHALL default to `63` and presently applies no range
validation.

#### Scenario: Failure bits are set

- **WHEN** a test expression is false for a row
- **THEN** that row's bitmap has the test's bit set

#### Scenario: NULL counts as failure

- **WHEN** a test expression is `NULL` for a row
- **THEN** that row's bitmap has the test's bit set, and direct resolution counts the row as failed

#### Scenario: Bit positions restart per bitmap

- **WHEN** three tests run with `bits_per_bitmap=2`
- **THEN** test 0 uses bit 0 of bitmap 0, test 1 bit 1 of bitmap 0, test 2 bit 0 of bitmap 1

#### Scenario: Column strategy validates bitmap width

- **WHEN** `BitMapColumnStrategy` is constructed with `bits_per_bitmap` `0`, `64`, or negative
- **THEN** construction raises `ValueError`

### Requirement: Per-test metric resolution and thresholds

Each test's threshold SHALL be read by invoking the test definition with no
arguments and reading `maximum_accepted_error_percentage`. The default SHALL be
`100`.

Resolution SHALL compute, for every test, the count of failed rows and the
total evaluated rows, and SHALL report `failed_percentage` as
`failed_rows / evaluated_rows * 100`, or `0.0` when the frame has no rows.
`status` SHALL be `FAILED` only when `failed_percentage` is strictly greater
than the threshold; equality SHALL pass. A threshold of `0` SHALL fail on any
failed row, and a threshold of `100` SHALL never fail.

`failed_rows` SHALL count rows failing one test; it SHALL NOT be interpreted
as a count of failed tests.

#### Scenario: Threshold boundary passes on equality

- **WHEN** a test fails 50% of rows with threshold `50`
- **THEN** its status is `PASS`

#### Scenario: Percentage above threshold fails

- **WHEN** a test fails 50% of rows with threshold `49.9`
- **THEN** its status is `FAILED`

#### Scenario: Zero threshold fails on any failure

- **WHEN** one of four rows fails and the threshold is `0`
- **THEN** the test status is `FAILED`

#### Scenario: Empty frame produces no failures

- **WHEN** resolution runs on an empty DataFrame
- **THEN** `failed_percentage` is `0.0`, counts are zero, and status is `PASS`

#### Scenario: Counts are reported per test

- **WHEN** a test fails two of four rows
- **THEN** `failed_rows` is `2` and `evaluated_rows` is `4`

### Requirement: Resolution uses one aggregation without collecting rows

Resolution SHALL compute all per-test failed counts and the total row count in
a single Spark aggregation over the result DataFrame. Only the aggregate row
SHALL be returned to the driver. The adapter SHALL NOT collect row-level data
or convert the DataFrame to pandas to compute metrics.

#### Scenario: Metrics come from one aggregate row

- **WHEN** `resolve=True` is requested
- **THEN** the strategy performs one `agg(...).first()` and builds every result from that row

### Requirement: Engine errors propagate

Expression construction and Spark evaluation errors SHALL propagate to the
caller rather than being converted into per-test `PASS` or `FAILED` results.

#### Scenario: Unknown column surfaces as an engine error

- **WHEN** a test references a column absent from the DataFrame
- **THEN** Spark raises its analysis exception and no result is fabricated

### Requirement: Failure record configuration

`Spark35ExecutorConfig` SHALL provide `emit_failure_records`, defaulting to
`False`. When true, the bitmap strategies SHALL emit failure records; when false
or omitted, they SHALL NOT emit a failure frame.

#### Scenario: Failure records are disabled by default

- **WHEN** a config is created without `emit_failure_records`
- **THEN** `emit_failure_records` is `False`
- **AND** execution returns `failures_df` as `None`

#### Scenario: Failure records are enabled

- **WHEN** a config is created with `emit_failure_records=True`
- **THEN** a bitmap strategy produces a failure frame

### Requirement: Per-row failure record generation

When `emit_failure_records` is true, `BITMAP_ARRAY` and `BITMAP_COLUMN` SHALL
populate `failures_df` with one row per failed (source row, test) pair.

Records SHALL be derived from the failure bitmap and the test expressions
without collecting row-level data to the driver and without reading the source a
second time.

#### Scenario: A row failing two tests produces two records

- **WHEN** records are enabled and a single source row fails two tests
- **THEN** `failures_df` contains two rows for that source row
- **AND** each record carries the corresponding test identity

#### Scenario: Passing rows produce no records

- **WHEN** records are enabled and a row passes every test
- **THEN** `failures_df` contains no row for that source row

#### Scenario: Failure rows pass through unchanged

- **WHEN** a row fails a test and records are enabled
- **THEN** the row appears exactly once for that test in `failures_df`

### Requirement: Failure record contents

Each failure row SHALL contain every column of the source row plus
`_dq_test_index`, `_dq_test_name`, `_dq_test_version`, `_dq_failure_kind`, and
optional `_dq_rule_id`, `_dq_rule_location`, `_dq_severity`, `_dq_dimension`,
and `_dq_description`.

#### Scenario: Original row values are preserved

- **WHEN** a failure record is produced
- **THEN** it contains every column of the source row
- **AND** the values are not modified or collected to the driver

#### Scenario: Contract identity is carried

- **WHEN** the failed test came from an ODCS contract rule
- **THEN** the record carries the rule id, location, severity, and dimension

### Requirement: Failure kind in Spark records

`_dq_failure_kind` SHALL be `NULL_RESULT` when the test expression evaluated to
`NULL` and `PREDICATE_FALSE` when it evaluated to `False`.

#### Scenario: Null and false failures differ

- **WHEN** one test returns `NULL` and another returns `False` for the same row
- **THEN** their records carry `NULL_RESULT` and `PREDICATE_FALSE` respectively

### Requirement: Empty and unsupported failure record cases

With no tests, `failures_df` SHALL be an empty frame containing the source and
record columns. `DIRECT_RESOLVE` SHALL reject `emit_failure_records=True` with
`ValueError` rather than returning an empty or misleading frame.

#### Scenario: No tests produce an empty frame

- **WHEN** records are enabled and no tests are supplied
- **THEN** `failures_df` contains zero rows
- **AND** it contains the expected record columns

#### Scenario: Direct resolve rejects failure records

- **WHEN** `DIRECT_RESOLVE` executes with `emit_failure_records=True`
- **THEN** execution raises `ValueError`
