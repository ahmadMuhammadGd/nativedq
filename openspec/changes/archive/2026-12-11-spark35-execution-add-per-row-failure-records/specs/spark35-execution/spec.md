# Spec Delta

## ADDED Requirements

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
