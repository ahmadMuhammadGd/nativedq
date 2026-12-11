"""Configuration models for the Iceberg artifact store."""

import re
from typing import Annotated, Dict, Literal, Mapping, Union

from nativedq.abc.dq_artifact import DQArtifactStoreConfig
from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    field_validator,
    model_validator,
)

FILE_IO_IMPL = "pyiceberg.io.pyarrow.PyArrowFileIO"
FILE_IO_IMPL_KEY = "py-io-impl"

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class S3StorageConfig(BaseModel):
    """S3-compatible object storage settings (AWS S3, MinIO, RustFS, ...)."""

    backend: Literal["s3"] = "s3"
    warehouse: str
    endpoint: str | None = None
    region: str | None = None
    access_key_id: str | None = None
    secret_access_key: str | None = None
    session_token: str | None = None
    path_style_access: bool | None = None
    properties: Dict[str, str] = Field(default_factory=dict)

    @field_validator("warehouse")
    @classmethod
    def _validate_warehouse(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("storage warehouse must not be empty")

        if not value.startswith("s3://") or not value[len("s3://") :].split("/", 1)[0]:
            raise ValueError(
                "S3 storage warehouse must be an s3://bucket/prefix URI, "
                f"got {value!r}"
            )

        return value

    def file_io_properties(self) -> Dict[str, str]:
        """Return the PyIceberg FileIO properties for this backend."""

        properties = {FILE_IO_IMPL_KEY: FILE_IO_IMPL}

        if self.endpoint is not None:
            properties["s3.endpoint"] = self.endpoint
        if self.region is not None:
            properties["s3.region"] = self.region
        if self.access_key_id is not None:
            properties["s3.access-key-id"] = self.access_key_id
        if self.secret_access_key is not None:
            properties["s3.secret-access-key"] = self.secret_access_key
        if self.session_token is not None:
            properties["s3.session-token"] = self.session_token
        if self.path_style_access is not None:
            properties["s3.force-virtual-addressing"] = (
                "false" if self.path_style_access else "true"
            )

        return {**properties, **self.properties}


class LocalStorageConfig(BaseModel):
    """Local filesystem storage settings for development and testing."""

    backend: Literal["local"] = "local"
    warehouse: str
    properties: Dict[str, str] = Field(default_factory=dict)

    @field_validator("warehouse")
    @classmethod
    def _validate_warehouse(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("storage warehouse must not be empty")

        if "://" in value:
            raise ValueError(
                "local storage warehouse must be a filesystem path, "
                f"got {value!r}"
            )

        return value

    def file_io_properties(self) -> Dict[str, str]:
        """Return the PyIceberg FileIO properties for this backend."""

        return {FILE_IO_IMPL_KEY: FILE_IO_IMPL, **self.properties}


_STORAGE_BACKENDS = {"s3": S3StorageConfig, "local": LocalStorageConfig}


def _select_storage_backend(value: object) -> object:
    if isinstance(value, Mapping):
        backend = value.get("backend", "s3")

        if backend not in _STORAGE_BACKENDS:
            raise ValueError(
                f"unsupported storage backend {backend!r}; "
                f"expected one of {sorted(_STORAGE_BACKENDS)}"
            )

        return {**value, "backend": backend}

    return value


StorageConfig = Annotated[
    Union[S3StorageConfig, LocalStorageConfig],
    BeforeValidator(_select_storage_backend),
    Field(discriminator="backend"),
]


class CatalogConfig(BaseModel):
    """Iceberg catalog settings, independent of the storage backend."""

    name: str = "nativedq"
    type: str
    uri: str | None = None
    properties: Dict[str, str] = Field(default_factory=dict)


class IcebergArtifactStoreConfig(DQArtifactStoreConfig):
    """Composed storage and catalog configuration for the Iceberg store."""

    storage: StorageConfig
    catalog: CatalogConfig
    namespace: str = "nativedq"
    test_table: str = "test_versions"
    execution_table: str = "execution_results"

    @field_validator("catalog")
    @classmethod
    def _validate_catalog_name(cls, value: CatalogConfig) -> CatalogConfig:
        _require_identifier(value.name, "catalog name")
        return value

    @field_validator("namespace")
    @classmethod
    def _validate_namespace(cls, value: str) -> str:
        segments = value.split(".")

        if not value or any(
            not segment or not _IDENTIFIER.fullmatch(segment) for segment in segments
        ):
            raise ValueError(
                "namespace must be dot-separated Iceberg identifiers without "
                f"empty segments, got {value!r}"
            )

        return value

    @field_validator("test_table", "execution_table")
    @classmethod
    def _validate_table_name(cls, value: str) -> str:
        _require_identifier(value, "table name")
        return value

    @model_validator(mode="after")
    def _validate_distinct_tables(self) -> "IcebergArtifactStoreConfig":
        if self.test_table == self.execution_table:
            raise ValueError("test_table and execution_table must differ")

        return self


def _require_identifier(value: str, label: str) -> None:
    if not _IDENTIFIER.fullmatch(value):
        raise ValueError(
            f"{label} must be a valid Iceberg identifier "
            f"(letters, digits and underscores, not starting with a digit), "
            f"got {value!r}"
        )


def catalog_config(config: IcebergArtifactStoreConfig) -> Dict[str, str]:
    """Translate the composed configuration into ``load_catalog`` properties."""

    properties = {
        "type": config.catalog.type,
        "warehouse": config.storage.warehouse,
    }

    if config.catalog.uri is not None:
        properties["uri"] = config.catalog.uri

    properties.update(config.catalog.properties)
    properties.update(config.storage.file_io_properties())

    return properties
