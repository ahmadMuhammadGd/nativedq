# nativedq

<p align="center">
  <img src="./docs/assets/logo.png" alt="NativeDQ logo" />
</p>

nativedq is an open-source data quality framework that validates data where it is
processed. Quality tests are written with the execution engine's native
expressions, executed by an engine adapter, and reported as per-test results
plus row-level failure information.

## Key capabilities

- **Native tests** — define checks as ordinary Python functions decorated with
  `@dq_test`; test bodies use PySpark expressions, not a nativedq-specific DSL.
- **Execute where the data lives** — the Spark 3.5 adapter runs tests against
  an existing DataFrame without moving data to another system.
- **Row-level attribution** — bitmap columns record which rows failed and which
  test caused each failure.
- **Per-row failure records** — opt in to a long-form frame with every source
  column, the failing test's identity, `NULL_RESULT` versus `PREDICATE_FALSE`,
  and ODCS rule id, location, severity, and dimension.
- **Per-test metrics** — status, failed rows, evaluated rows, and failed
  percentage computed with a single aggregation per execution.
- **ODCS contracts** — execute ODCS v3.2.0 custom quality rules that reference
  `@dq_test` implementations by Python import path.
- **Portable artifacts** — persist test versions and execution metrics in
  Apache Iceberg tables through a caller-invoked persistence adapter.
- **Pluggable adapters** — execution adapters register through the
  `nativedq.executors` entry-point group; persistence adapters are constructed
  by the caller.

The core installs and imports without an execution engine.

## Quick start

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), and a JVM for
Spark execution (Java 17 was used for verification).

```bash
uv sync
uv run python examples/odcs/run_example.py
```

The example runs the full cycle: it executes an ODCS contract, prints per-test
metrics and per-row failures, persists the execution to a local Iceberg
warehouse under `examples/odcs/build/`, and reads the tables back.

A minimal test and execution:

```python
from nativedq import dq_test
from nativedq.runtime.loaders import load_executor
from nativedq_spark35_executor import Spark35ExecutorConfig
from pyspark.sql import functions as F


@dq_test
def positive(column: str = "value"):
    """value must be positive"""
    return F.col(column) > 0


executor = load_executor("spark35", Spark35ExecutorConfig(df=source_df))
result = executor.run(tests=[positive], resolve=True)
result.result_df.show()  # bitmap failure column

# Optional: one row per failed (row, test) with the failure kind
config = Spark35ExecutorConfig(df=source_df, emit_failure_records=True)
failures = load_executor("spark35", config).run(tests=[positive]).failures_df
```

## Architecture

```text
                Application
          ┌──────────┴──────────┐
          ▼                     ▼
nativedq-executor-spark35   nativedq-iceberg-artifact
 (execution adapter)        (persistence adapter)
          │                     │
          ▼                     ▼
       pyspark             Apache Iceberg
          │                     │
          └──────────┬──────────┘
                     ▼
                  nativedq
     (core: tests, results, contracts, interfaces)
```

Execution adapters run tests and return results. Persistence adapters accept a
result plus dataset identity and write open, queryable tables. The application
passes results from the former to the latter.

The core never imports an adapter. See
[Core and adapter architecture](docs/architecture/core-adapter.md).

## Available adapters

Adapters depend on the core; the core never depends on them. The core installs
without any adapter.

| Adapter | Role | Package | Discovery |
| --- | --- | --- | --- |
| Spark 3.5 executor | Execution (`PySpark >=3.5,<3.6`) | `nativedq-executor-spark35` | `nativedq.executors` entry point `spark35` |
| Iceberg artifact store | Persistence (`Apache Iceberg`) | `nativedq-iceberg-artifact` | none; constructed by the caller |

Spark 3.5 is the only execution adapter in this repository. Install either
adapter with the workspace (`uv sync`) or from a built wheel; installing from an
index is not supported while the `nativedq` distribution name is unresolved.
See [Installation](docs/guides/installation.md).

The `nativedq-iceberg-artifact` adapter implements the core `ArtifactStore`. It
registers test-definition versions once and writes one row per test result,
partitioned by UTC execution day. Persistence is caller-driven: no executor or
contract run invokes it, and `result_df`/`failures_df` are never persisted. See
the [Spark 3.5 executor documentation](docs/packages/executor-spark35.md) and
the [Iceberg artifact store documentation](docs/packages/iceberg-artifact.md).

## Documentation

All project documentation is under [`docs/`](docs/README.md):

- [Architecture overview](docs/architecture/overview.md)
- [Core package](docs/packages/core.md)
- [Spark 3.5 executor](docs/packages/executor-spark35.md)
- [Iceberg artifact store](docs/packages/iceberg-artifact.md)
- [Installation](docs/guides/installation.md) and
  [usage](docs/guides/usage.md)
- [ODCS integration](docs/reference/odcs.md)
- [Implementation status](docs/reference/implementation-status.md)
- [Specification baseline](docs/reference/specification-baseline.md)
- [Glossary](docs/glossary.md)
- [Packaging standard](docs/standards/packaging.md)
- [Development](docs/guides/development.md)
