## **Glossary**

### **Test Definition**

A test definition is a function that describes how a data quality test should be performed. It encapsulates the validation logic and may incorporate domain-specific business rules.

Test definitions are independent of specific datasets and column names. Instead, they accept parameters that identify the data to be tested, allowing the same definition to be reused across different datasets.

For example:

```python
@dq_test(engine="spark")
def is_valid_currency_amount(column: str):
    """
    Validate that currency amounts are non-null and positive.

    Conditions:
        - The amount must not be null.
        - The amount must be greater than zero.
    """
    amount = f.col(column)
    return (amount.isNotNull()) & (amount > 0)
```

> **Engine dependency:** Test definitions are engine-specific. The implementation must use operations supported by the target execution engine.

### **Test Call**

A test call represents an invocation of a test definition. It bundles the executable function together with its arguments and configuration into a single object, making it ready for execution by the corresponding execution engine.

> Test definition describes *how to test*, while a test call specifies *what to execute and with which parameters*.

### **Open Data Contract Standard (ODCS)**

An open standard for defining and exchanging data contracts between data producers and consumers. It provides a structured specification for describing datasets, schemas, quality expectations, SLAs, and other data contract properties.

**nativedq** uses ODCS as an interoperability layer for expressing and exchanging data quality expectations, helping bridge its native testing model with a standardized data contract format.


### **Execution Engine**
Execution engines abstract the execution process from the test definition and call lifecycle, allowing tests to run on supported processing frameworks such as Apache Spark.

The execution engine is responsible for:
- Execution: Running test functions against the target dataset.
- Evaluation: Evaluating the validation conditions for each record.
- Result collection: Collecting test outcomes, metrics, and failed records.
- Artifact generation: Producing execution artifacts through the configured artifact backend.


### **Artifacts**

Artifacts are the persistent outputs generated during or after test execution. They provide a record of what was tested and the outcomes of the execution.

Depending on the execution engine and artifact backend, **nativedq** artifacts may include:

- **Execution metadata:** Run identifiers, timestamps, execution status, and execution context.
- **Test results:** Individual test outcomes, metrics, and failure details.
- **Failed rows:** Records that violated defined quality expectations.
- **Reports:** Human-readable summaries of execution results.

Artifacts make execution outcomes traceable, inspectable, and available for downstream analysis and integrations.

### How These Components Interact With Each Other
```mermaid
flowchart TD
    subgraph INPUT["1. Contract & Test Definitions"]

        PY["Python Test Definitions"]
        REG["Test Registry (PY Modules)"]
        ODCS["ODCS YAML File"] 

        PY --> REG --> ODCS
 
    end

    subgraph BUILD["2. Contract Resolution"]
        RESOLVE["Resolve implementation"]
        CALLS["Construct Test Calls<br/>Function + Parameters + Configuration"]

        ODCS --> RESOLVE
        RESOLVE --> CALLS
    end

    subgraph DATASOURCE["External Data Source"]
        DATA["Target Dataset"]
    end

    subgraph RUNTIME["3. Execution"]
        EVALUATE["Evaluate Test Calls"]
        OUTPUT["Execution Results<br/>Test Metrics + Row Violations"]

        DATA --> EVALUATE
        CALLS --> EVALUATE
        EVALUATE --> OUTPUT
    end

    subgraph ARTIFACTS["4. Results & Artifacts"]
        TEST_RESULTS["Test Results<br/>Status, Failed Rows,<br/>Evaluated Rows, Failure %"]
        ROW_RESULTS["Row-Level Results"]

        OUTPUT --> TEST_RESULTS
        OUTPUT --> ROW_RESULTS
    end

    classDef contract fill:#0D1B21,color:#fff,stroke:#FF6B45
    classDef definitions fill:#0D1B21,color:#fff,stroke:#14806A
    classDef processing fill:#0D1B21,color:#fff,stroke:#14806A
    classDef results fill:#0D1B21,color:#fff,stroke:#FF6B45

    class ODCS contract
    class PY,REG,RESOLVE,CALLS definitions
    class DATA,EVALUATE processing
    class OUTPUT,TEST_RESULTS,ROW_RESULTS results
```