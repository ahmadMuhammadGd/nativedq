from pathlib import Path

import pytest
from artifact_helpers import make_dataset
from nativedq_iceberg_artifact.config import (
    CatalogConfig,
    IcebergArtifactStoreConfig,
    LocalStorageConfig,
    catalog_config,
)
from pyiceberg.catalog import load_catalog


@pytest.fixture
def config(tmp_path: Path) -> IcebergArtifactStoreConfig:
    return IcebergArtifactStoreConfig(
        storage=LocalStorageConfig(warehouse=str(tmp_path / "warehouse")),
        catalog=CatalogConfig(
            type="sql", uri=f"sqlite:///{tmp_path / 'catalog.db'}"
        ),
    )


@pytest.fixture
def catalog(config: IcebergArtifactStoreConfig):
    return load_catalog(config.catalog.name, **catalog_config(config))


@pytest.fixture
def dataset():
    return make_dataset()
