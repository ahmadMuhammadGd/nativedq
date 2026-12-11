from abc import ABC, abstractmethod

from nativedq.definitions.dq_dataset import DQDataset
from nativedq.execution.dq_execution_result import DQExecutionResult
from pydantic import BaseModel, ConfigDict


class DQArtifactStoreConfig(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)


class ArtifactStore(ABC):
    @abstractmethod
    def store(self, dataset:DQDataset, results: DQExecutionResult) -> None:
        raise NotImplementedError
