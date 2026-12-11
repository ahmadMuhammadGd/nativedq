from datetime import datetime
from typing import Any, Dict, Generic, List, TypeVar
from uuid import uuid4

from nativedq.execution.dq_test_result import DQTestResult
from pydantic import BaseModel, ConfigDict, Field

T = TypeVar('T')

class DQExecutionResult(BaseModel, Generic[T]):
    uuid: str = Field(default_factory=lambda : uuid4().__str__())
    test_results: List[DQTestResult]
    result_df: T
    failures_df: T | None = None
    generated_at: datetime = Field(default_factory=datetime.now)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    model_config = ConfigDict(arbitrary_types_allowed=True)