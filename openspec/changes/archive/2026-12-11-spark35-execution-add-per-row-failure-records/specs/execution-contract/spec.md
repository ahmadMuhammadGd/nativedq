# Spec Delta

## ADDED Requirements

### Requirement: Failure frame on execution results

`DQExecutionResult[T]` SHALL expose an optional `failures_df` field holding an
engine-native long-form failure frame or `None`. The field SHALL default to
`None`, and results constructed without it SHALL remain valid.

#### Scenario: Failure frame defaults to none

- **WHEN** an execution result is created without a failure frame
- **THEN** `failures_df` is `None`
- **AND** construction succeeds regardless of the execution engine

#### Scenario: An engine supplies failure records

- **WHEN** an executor produces failure records and constructs the result with them
- **THEN** `failures_df` is the supplied engine-native frame
- **AND** the existing result fields are unchanged

#### Scenario: An engine does not support failure records

- **WHEN** an executor does not produce failure records
- **THEN** `failures_df` remains `None`
- **AND** the executor still satisfies the result contract

### Requirement: Failure kind contract

The core SHALL define engine-independent failure kinds `NULL_RESULT` and
`PREDICATE_FALSE`. `NULL_RESULT` SHALL mean a test expression evaluated to
`NULL`; `PREDICATE_FALSE` SHALL mean it evaluated to `False`.

#### Scenario: Null failures are distinguishable

- **WHEN** a test expression evaluates to `NULL` for a failed row
- **THEN** its failure kind is `NULL_RESULT`

#### Scenario: False predicates are distinguishable

- **WHEN** a test expression evaluates to `False` for a failed row
- **THEN** its failure kind is `PREDICATE_FALSE`

### Requirement: Failure record attributes

A failure record SHALL identify one failed (source row, test) pair with
`test_index`, `test_name`, `test_version`, `failure_kind`, and optional
`rule_id`, `location`, `severity`, `dimension`, and `description`.

The record SHALL NOT store row values; the engine-native failure frame carries
them alongside the record.

#### Scenario: Rule identity is carried when available

- **WHEN** the failed test was resolved from an ODCS rule
- **THEN** its failure record carries the rule id, contract location, severity, and dimension

#### Scenario: Directly executed tests leave rule fields empty

- **WHEN** the failed test was executed directly rather than from a contract
- **THEN** its failure record's optional rule fields are empty
- **AND** its test identity fields are populated

#### Scenario: Row values are not part of the record

- **WHEN** a failure record is created for a source row
- **THEN** the record contains no source column values
- **AND** the engine-native failure frame associates the record with that row
