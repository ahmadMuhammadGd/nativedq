# odcs-contracts Specification

## Purpose

Load, validate, and execute quality rules declared in an Open Data Contract
Standard (ODCS) v3.2.0 contract. ODCS remains the contract representation;
executable rules resolve to existing `@dq_test` definitions, and execution is
delegated to a DQT executor. The integration adds no rule DSL, expression
parser, or second execution framework.

Verified against `packages/nativedq-core/src/nativedq/odcs/`, the core ODCS
tests, the Spark contract-execution tests, and `examples/odcs/`.

## Requirements

### Requirement: Single supported ODCS version and structural validation

DQT SHALL support ODCS `apiVersion` `v3.2.0` only. Loading SHALL reject any
other `apiVersion` with `UnsupportedODCSVersionError` before schema validation.

YAML parsing SHALL reject invalid YAML and non-mapping documents with
`ContractValidationError`. The document SHALL be validated against the
`schema.json` bundled with the installed `open-data-contract-standard`
release, and then mapped to the official `OpenDataContractStandard` model.
Schema or model failures SHALL raise `ContractValidationError` that includes
the source and JSON path when available.

Standard contract fields SHALL be preserved on the parsed model.

#### Scenario: Valid contract is loaded

- **WHEN** a contract declares `apiVersion: v3.2.0` and satisfies the schema
- **THEN** `ODCSContract.load`/`from_string` returns the parsed contract and preserves its standard fields

#### Scenario: Unsupported version is rejected

- **WHEN** a contract declares `apiVersion: v3.1.0`
- **THEN** loading raises `UnsupportedODCSVersionError` naming the supported version

#### Scenario: Malformed contract is rejected

- **WHEN** the text is invalid YAML, is not a top-level mapping, violates the schema, or cannot map to the ODCS model
- **THEN** loading raises `ContractValidationError` with source context

### Requirement: Quality rule collection in document order

`ODCSContract.quality_rules()` SHALL return every rule declared on schema
objects and on schema properties. Object-level rules SHALL precede
property-level rules, and each rule SHALL carry its location, schema name, and
column name when declared on a property.

#### Scenario: Object and property rules are collected

- **WHEN** a contract declares one schema-quality rule and one property-quality rule
- **THEN** locations are `schema[0].quality[0]` and `schema[0].properties[0].quality[0]`, in that order
- **AND** the second rule reports column name `value`

#### Scenario: Contract without quality rules

- **WHEN** a valid contract declares no quality rules
- **THEN** `quality_rules()` returns an empty list

### Requirement: Rule resolution to native test definitions

Resolution SHALL accept only quality rules with:

- `type: custom`;
- `engine: nativedq`;
- a non-empty string `implementation` in `package.module.attribute` form;
- a non-empty unique `id`.

The implementation path SHALL resolve to an object that is already a
`DQTest` instance. Resolution SHALL return `ContractDQTest` definitions that
preserve `contract_rule_id`, `implementation`, `location`, the contract rule's
`description`, `severity`, and `dimension`, alongside the normal test identity.

Resolution SHALL reject, with `ContractRuleError`: non-custom rule types,
other engines, missing/non-string implementation, missing module, failed
module import, missing attribute, non-`DQTest` target, missing rule `id`, and
duplicate rule ids. All resolution failures in a contract SHALL be reported
together in one `ContractRuleError`; no rule SHALL be silently skipped.

#### Scenario: Custom rule resolves

- **WHEN** a rule declares `type: custom`, `engine: nativedq`, and an implementation importing an `@dq_test` definition
- **THEN** resolution returns a `ContractDQTest` whose rule id and test name remain independent

#### Scenario: Multiple rules may share an implementation

- **WHEN** two rules reference the same `@dq_test` definition with different arguments
- **THEN** resolution returns two tests carrying their own rule ids and arguments

#### Scenario: Unsupported rules are reported together

- **WHEN** a contract contains an unimportable rule and a `library` rule
- **THEN** `resolve_tests` raises one `ContractRuleError` mentioning both rule locations

#### Scenario: Duplicate rule ids are rejected

- **WHEN** two rules declare the same `id`
- **THEN** resolution raises `ContractRuleError` naming the duplicate id and its first location

### Requirement: Rule arguments and threshold from customProperties

ODCS `customProperties` SHALL carry the test function's arguments. Each
property name SHALL match a parameter of the resolved test; every required
parameter SHALL be supplied; positional-only parameters SHALL be rejected.
Unknown, duplicate, and missing properties SHALL raise `ContractRuleError`.

The reserved property `maximum_accepted_error_percentage` SHALL set the rule's
threshold. It SHALL be a number (not a boolean) in `0..100`; omission SHALL
default to `100`. Duplicate threshold declarations SHALL be rejected.

#### Scenario: Arguments are supplied by contract

- **WHEN** a rule declares `column: email` and the test accepts `column`
- **THEN** the resolved definition carries `{"column": "email"}` and executors can call it without arguments

#### Scenario: Threshold is applied per rule

- **WHEN** a rule declares `maximum_accepted_error_percentage: 0`
- **THEN** the resolved definition yields threshold `0.0`

#### Scenario: Invalid argument mappings are rejected

- **WHEN** a rule supplies an unknown property, omits a required parameter, declares a property twice, or uses a positional-only parameter
- **THEN** resolution raises `ContractRuleError` describing the problem

#### Scenario: Invalid thresholds are rejected

- **WHEN** the threshold is a string, boolean, below `0`, or above `100`
- **THEN** resolution raises `ContractRuleError`

### Requirement: Contract execution through the existing executor

`execute_contract(contract, executor, *, resolve=True)` SHALL resolve every
rule before execution. If any rule cannot be resolved, it SHALL raise
`ContractRuleError` without invoking the executor.

On success it SHALL invoke `executor.run(tests=<resolved tests>,
resolve=<resolve>)` and return the executor's normal `DQExecutionResult`;
there SHALL be no ODCS-specific result type. Row-level failure
representations SHALL remain the executor strategy's normal output.

Engine errors SHALL propagate; they SHALL NOT be converted to passes.

#### Scenario: Resolved rules execute in contract order

- **WHEN** a contract with three rules executes through the Spark executor
- **THEN** `test_results` contains three results in contract order, each carrying its `contract_rule_id`

#### Scenario: Resolution failure prevents execution

- **WHEN** any rule is unresolvable
- **THEN** `execute_contract` raises `ContractRuleError` and the executor is not called

#### Scenario: resolve flag is forwarded

- **WHEN** `execute_contract(..., resolve=False)` is called
- **THEN** the executor receives `resolve=False`

#### Scenario: Engine errors propagate

- **WHEN** a resolved test references a missing column during Spark execution
- **THEN** Spark's exception propagates to the caller

### Requirement: Contract and rule attribution in result metadata

`execute_contract` SHALL add an `odcs` entry to `result.metadata` without
removing existing entries. The entry SHALL contain an ISO-8601 UTC
`executed_at` timestamp and:

- `contract`: `id`, `version`, `apiVersion`, `name`, `source`, and a list of
  schemas with `name` and `physicalName`;
- `rules`: one entry per resolved rule with `index`, `rule_id`,
  `implementation`, `location`, `test_name`, `description`, `severity`,
  `dimension`, and `maximum_accepted_error_percentage`.

#### Scenario: Metadata preserves contract identity and rule mapping

- **WHEN** a contract executes
- **THEN** `metadata["odcs"]["contract"]` identifies the contract and source
- **AND** `metadata["odcs"]["rules"]` maps each rule index to its rule id, implementation, location, and test name

### Requirement: Safety boundary for contract-supplied code references

DQT SHALL NOT execute SQL or code embedded in a contract and SHALL NOT accept
arbitrary expressions. Resolution SHALL only import the module named by
`implementation` and accept an existing `DQTest` instance. Contracts SHALL be
treated as trusted configuration because importing a module executes its
import-time code.

#### Scenario: Contract text cannot introduce executable SQL

- **WHEN** a contract declares a `sql` quality rule
- **THEN** resolution rejects it as unsupported rather than executing SQL
