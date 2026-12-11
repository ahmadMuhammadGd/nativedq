import hashlib
from typing import Any, Generic, Optional, TypeVar
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar('T')

class DQDataset(BaseModel, Generic[T]):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    name: str
    df: Optional[T] = None
    database: str | None = None
    namespace: str | None = None
    schema_name: str | None = None
    table_name: str | None = None
    physical_path: str | None = None
    other: dict[str, Any] = Field(default_factory=dict)


    @property
    def uuid(self) -> str:
        if self.physical_path:
            identity = f"path:{self.physical_path}:{self.name}"
        elif self.database and self.table_name:
            identity = ":".join(
                (
                    "table",
                    self.database,
                    self.namespace or "",
                    self.schema_name or "",
                    self.table_name or "",
                    self.name
                )
            )
        else:
            raise ValueError(
                "Cannot generate dataset UUID."
                "\nProvide either:"
                "\n- physical_path"
                "\n- database and table_name"
            )

        return hashlib.sha256((f"{NAMESPACE_URL}:{identity}").encode()).hexdigest()