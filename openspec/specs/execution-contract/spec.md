# execution-contract Specification

## Purpose

Define the engine-independent interfaces between the core and executors:
the executor and strategy abstractions, result models, and runtime discovery
of installed executor plugins. The core SHALL remain importable without any
engine adapter.

Verified against `packages/nativedq-core/src/nativedq/abc/`,
`.../execution/`, `.../runtime/loaders.py`, the Spark 3.5 adapter's public
`run` method, and the tests for both packages.

## Requirements

### Requirement: Executor and strategy abstractions

The core SHALL define `DQExecutor[T]` with an abstract
`run(df, tests, resolve=False) -> DQExecutionResult[T]` method and
`DQExecutorConfig`, a pydantic base model allowing arbitrary types.

The core SHALL define `DQExecutionStrategy[T]` with abstract
`execute(df, tests, resolve=False) -> DQExecutionResult` and
`resolve(df, tests) -> list[DQTestResult]` methods.

The core SHALL NOT import or instantiate a concrete executor.

#### Scenario: A third-party executor implements the contract

- **WHEN** a class subclasses `DQExecutor` and implements `run`
- **THEN** it can be used wherever a `DQExecutor` is accepted
- **AND** the core performs no engine-specific work on its behalf

#### Scenario: Core imports without an engine

- **WHEN** only the core distribution is installed and `nativedq` is imported
- **THEN** importing succeeds without PySpark or an adapter being installed

### Requirement: Execution result models

`DQExecutionResult[T]` SHALL contain:

- `uuid`: a unique string generated per result instance;
- `test_results`: a list of `DQTestResult`;
- `result_df`: the engine-native result (generic `T`);
- `generated_at`: a datetime defaulting to now, used as the artifact execution
  time;
- `metadata`: a dictionary defaulting to empty.

`DQTestResult` SHALL contain `test`, `status` (`PASS` or `FAILED`),
`failed_percentage`, and optional `failed_rows` and `evaluated_rows` counts.

#### Scenario: Result identity and defaults

- **WHEN** two execution results are created without an explicit uuid or metadata
- **THEN** each has a non-empty distinct uuid
- **AND** each has empty metadata by default

#### Scenario: Per-test results carry counts

- **WHEN** a test result is created with failed and evaluated row counts
- **THEN** those counts remain distinct from the test's status and percentage

#### Scenario: Execution time defaults to now

- **WHEN** an execution result is created without an explicit timestamp
- **THEN** `generated_at` is a datetime close to the creation time
- **AND** a supplied timestamp is preserved unchanged

### Requirement: Executor discovery through entry points

The core SHALL discover executors registered in the `nativedq.executors`
entry-point group. Discovery SHALL return a mapping from entry-point name to
the loaded object. A duplicate name in the group SHALL raise `ValueError`.

Loading a named executor SHALL instantiate it with the supplied
`DQExecutorConfig`. An unknown name SHALL raise `ValueError` that lists the
available executor names.

#### Scenario: Installed adapter is discovered

- **WHEN** `nativedq-executor-spark35` is installed and `discover_executors()` runs
- **THEN** the mapping contains `spark35` mapped to `Spark35Executor`

#### Scenario: Core alone discovers nothing

- **WHEN** only the core is installed and `discover_executors()` runs
- **THEN** the result is an empty mapping

#### Scenario: Unknown executor is reported with alternatives

- **WHEN** `load_executor("unknown", config)` is called
- **THEN** `ValueError` names the requested executor and lists available names

#### Scenario: Duplicate registration is rejected

- **WHEN** two installed distributions register the same entry-point name
- **THEN** `discover_executors()` raises `ValueError`

### Requirement: Contract execution requires no dataframe argument

An executor invoked through the ODCS contract API SHALL accept
`run(tests=..., resolve=...)` without a dataframe argument, obtaining its data
from its own configuration. The core's abstract `DQExecutor.run` signature
retains a `df` parameter for direct execution.

#### Scenario: Spark executor runs resolved contract tests

- **WHEN** `execute_contract(contract, Spark35Executor(...))` runs
- **THEN** the executor is called with `tests` and `resolve` only
- **AND** it executes against the DataFrame in its configuration

### Requirement: Failure frame on execution results

`DQExecutionResult[T]` SHALL expose an optional `failures_df` field holding an
engine-native long-form failure frame or `None`. The field SHALL default to
`None`, and results constructed without it SHALL remain valid.

The core SHALL define this carrier field and the portable failure-record model;
producing the engine-native frame is the responsibility of each executor
capability.

#### Scenario: Failure frame defaults to none

- **WHEN** an execution result is created without a failure frame
- **THEN** `failures_df` is `None`
- **AND** construction succeeds regardless of the execution engine

#### Scenario: An executor supplies failure records

- **WHEN** an executor produces failure records and constructs the result with them
- **THEN** `failures_df` is the supplied engine-native frame
- **AND** the existing result fields are unchanged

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

