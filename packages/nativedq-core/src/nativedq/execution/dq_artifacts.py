
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict


class DQArtifactRecord(BaseModel):
    """Base model for persisted NativeDQ records."""

    model_config = ConfigDict(extra="forbid")


class DQTestVersionRecord(DQArtifactRecord):
    """Registered test implementation and configuration."""

    test_version: str
    test_name: str | None = None
    description: str | None = None
    target_engine: str | None = None
    implementation: str | None = None
    parameters: str | None = None
    configuration: str | None = None
    registered_at: AwareDatetime | None = None

class DQExecutionResultRecord(DQArtifactRecord):
    execution_uuid: UUID

    # Dataset identity
    database: str | None = None
    namespace: str | None = None
    schema_name: str | None = None
    table_name: str | None = None
    physical_path: str | None = None

    # Execution metadata
    dataset_id: str
    dataset_name: str | None = None

    test_version: str
    test_name: str | None = None
    tested_columns: list[str | None] | None = None
    target_engine: str | None = None
    executed_at: AwareDatetime
    status: str | None = None
    failed_percentage: float | None = None
    failed_rows: int | None = None
    evaluated_rows: int | None = None
    metadata: str | None = None
