# test-definition Specification

## Purpose

Define data-quality tests as ordinary Python callables wrapped by `@dq_test`.
The core binds arguments, exposes parameter metadata, and derives a
deterministic version identifier without interpreting a rule language. Test
bodies are supplied by the caller and are engine-native where an engine is
used.

Verified against `packages/nativedq-core/src/nativedq/definitions/dq_test.py`,
`.../models/dq_test_call.py`, `.../models/dq_test_parameter.py`,
`.../decorators/dq_test_decorator.py`, and the tests under
`packages/nativedq-core/src/tests/definitions/`.

## Requirements

### Requirement: Native test definitions

The core SHALL wrap a Python callable in a `DQTest` definition through the
`@dq_test` decorator. The decorator SHALL support both bare
`@dq_test` usage and configured `@dq_test(name=..., description=...,
target_engine=...)` usage. Wrapping SHALL NOT register the test in a global
registry.

#### Scenario: Bare decorator infers metadata

- **WHEN** a function named `positive_rule` with a docstring is decorated with `@dq_test`
- **THEN** the resulting `DQTest` has `name == "positive_rule"`
- **AND** its `description` is the function docstring
- **AND** `target_engine` is `None`

#### Scenario: Explicit metadata overrides inferred values

- **WHEN** `@dq_test(name="is_positive", description="value must be positive", target_engine="spark")` decorates a function
- **THEN** the resulting `DQTest` carries those explicit values
- **AND** the original function remains available as `func`

#### Scenario: Missing docstring yields no description

- **WHEN** an undecorated-by-docstring function is wrapped in `DQTest`
- **THEN** `description` is `None`

### Requirement: Test parameter metadata

A `DQTest` SHALL expose its callable's parameters as `DQTestParameter` entries
in declaration order, each carrying `name`, `annotation`, and `default`.
Missing defaults SHALL be represented as `None`. Parameters SHALL include
positional-or-keyword and keyword-only parameters.

#### Scenario: Parameters are derived from the signature

- **WHEN** a test function declares `def test(col: str, limit: float = 0.05)`
- **THEN** `test_parameters` is `[("col", str, None), ("limit", float, 0.05)]`

#### Scenario: Keyword-only parameters are included

- **WHEN** a test function declares `def test(col: str, *, case_sensitive: bool = True)`
- **THEN** `test_parameters` contains both `col` and `case_sensitive`

### Requirement: Argument binding and threshold carrier

Calling a `DQTest` SHALL bind the supplied arguments with the callable's
signature, apply declared defaults, and return a `DQTestCall` carrying the
bound parameter values and a `maximum_accepted_error_percentage` value.
Calling SHALL NOT mutate the definition.

`DQTestCall.maximum_accepted_error_percentage` SHALL default to `100` when it
is omitted or passed as `None`. An explicit `0` SHALL be preserved.

Binding SHALL raise `TypeError` for a missing required argument or an unknown
keyword argument.

#### Scenario: Call binds explicit arguments

- **WHEN** `definition(col="age", maximum_accepted_error_percentage=80)` is called
- **THEN** the returned `DQTestCall` has parameter `("col", "age")`
- **AND** its threshold is `80`

#### Scenario: Threshold is per invocation

- **WHEN** the same definition is called twice with thresholds `5` and `80`
- **THEN** each call carries its own threshold

#### Scenario: Defaults are applied

- **WHEN** a definition with `limit: float = 0.05` is called without `limit`
- **THEN** the call contains `("limit", 0.05)`

#### Scenario: Zero threshold is preserved

- **WHEN** a call passes `maximum_accepted_error_percentage=0`
- **THEN** the call's threshold is `0`, not `100`

#### Scenario: Invalid arguments are rejected

- **WHEN** a call omits a required argument or supplies an unknown keyword
- **THEN** binding raises `TypeError`

#### Scenario: Definitions are not mutated

- **WHEN** the same definition is called with different arguments
- **THEN** its `name`, `func`, and metadata remain unchanged

### Requirement: Deterministic test versioning

Every `DQTest` SHALL expose a `version` computed field containing a 64-character
hexadecimal SHA-256 digest. The digest SHALL be computed from the callable's
source text, its signature, and the definition's configuration fields other
than `func`, including subclass fields.

The digest SHALL be stable for an unchanged definition across executions and
SHALL change when the source, signature, or configuration changes. The version
SHALL NOT use Python's built-in `hash()`.

#### Scenario: Unchanged definitions keep their version

- **WHEN** `version` is read twice from unchanged definitions
- **THEN** both values are equal, 64 characters long, and hexadecimal

#### Scenario: Configuration changes the version

- **WHEN** two definitions differ in `name`, parameter defaults, implementation, or a subclass field such as `arguments`
- **THEN** their versions differ

#### Scenario: Version is a computed field

- **WHEN** a definition is inspected
- **THEN** `version` is available without being supplied by the caller
- **AND** it is not a stored configuration field of the model
