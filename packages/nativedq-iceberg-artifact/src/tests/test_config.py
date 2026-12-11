import pytest
from nativedq_iceberg_artifact.config import (
    CatalogConfig,
    IcebergArtifactStoreConfig,
    LocalStorageConfig,
    S3StorageConfig,
    catalog_config,
)
from pydantic import ValidationError


def make_config(
    storage: dict | None = None,
    catalog: dict | None = None,
    **overrides,
) -> IcebergArtifactStoreConfig:
    values = {
        "storage": storage or {"warehouse": "s3://bucket/prefix"},
        "catalog": catalog or {"type": "sql"},
    }
    values.update(overrides)
    return IcebergArtifactStoreConfig(**values)


class TestStorageModels:
    def test_s3_defaults(self):
        storage = S3StorageConfig(warehouse="s3://bucket/prefix")

        assert storage.backend == "s3"
        assert storage.endpoint is None
        assert storage.region is None
        assert storage.access_key_id is None
        assert storage.secret_access_key is None
        assert storage.session_token is None
        assert storage.path_style_access is None
        assert storage.properties == {}

    def test_local_defaults(self):
        storage = LocalStorageConfig(warehouse="/tmp/warehouse")

        assert storage.backend == "local"
        assert storage.properties == {}

    def test_s3_is_the_default_backend(self):
        storage = make_config(storage={"warehouse": "s3://bucket/prefix"}).storage

        assert isinstance(storage, S3StorageConfig)
        assert storage.backend == "s3"

    def test_local_backend_is_selected(self):
        storage = make_config(
            storage={"backend": "local", "warehouse": "/tmp/warehouse"}
        ).storage

        assert isinstance(storage, LocalStorageConfig)

    def test_explicit_s3_backend_is_selected(self):
        storage = make_config(
            storage={"backend": "s3", "warehouse": "s3://bucket/prefix"}
        ).storage

        assert isinstance(storage, S3StorageConfig)

    def test_invalid_backend_is_rejected(self):
        with pytest.raises(ValidationError, match="unsupported storage backend"):
            make_config(
                storage={"backend": "gcs", "warehouse": "gs://bucket/prefix"}
            )

    def test_store_config_composes_defaults(self):
        config = make_config()

        assert isinstance(config.storage, S3StorageConfig)
        assert isinstance(config.catalog, CatalogConfig)
        assert config.namespace == "nativedq"
        assert config.test_table == "test_versions"
        assert config.execution_table == "execution_results"

    def test_catalog_config_has_no_storage_fields(self):
        assert set(CatalogConfig.model_fields) == {"name", "type", "uri", "properties"}


class TestStorageValidation:
    @pytest.mark.parametrize("warehouse", ["", "   "])
    def test_s3_rejects_empty_warehouse(self, warehouse):
        with pytest.raises(ValidationError, match="must not be empty"):
            S3StorageConfig(warehouse=warehouse)

    @pytest.mark.parametrize(
        "warehouse",
        ["bucket/prefix", "s3://", "s3:///prefix", "s3:///"],
    )
    def test_s3_rejects_non_s3_warehouse(self, warehouse):
        with pytest.raises(ValidationError, match="s3://bucket/prefix"):
            S3StorageConfig(warehouse=warehouse)

    @pytest.mark.parametrize("warehouse", ["", "   "])
    def test_local_rejects_empty_warehouse(self, warehouse):
        with pytest.raises(ValidationError, match="must not be empty"):
            LocalStorageConfig(warehouse=warehouse)

    @pytest.mark.parametrize("warehouse", ["s3://bucket/prefix", "file:///tmp/wh"])
    def test_local_rejects_uri_warehouse(self, warehouse):
        with pytest.raises(ValidationError, match="filesystem path"):
            LocalStorageConfig(warehouse=warehouse)

    def test_s3_file_io_properties(self):
        storage = S3StorageConfig(
            warehouse="s3://bucket/prefix",
            endpoint="http://localhost:9000",
            region="us-east-1",
            access_key_id="key",
            secret_access_key="secret",
            session_token="token",
            path_style_access=True,
        )

        assert storage.file_io_properties() == {
            "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
            "s3.endpoint": "http://localhost:9000",
            "s3.region": "us-east-1",
            "s3.access-key-id": "key",
            "s3.secret-access-key": "secret",
            "s3.session-token": "token",
            "s3.force-virtual-addressing": "false",
        }

    def test_s3_virtual_addressing_when_path_style_disabled(self):
        storage = S3StorageConfig(
            warehouse="s3://bucket/prefix", path_style_access=False
        )

        assert storage.file_io_properties()["s3.force-virtual-addressing"] == "true"

    def test_s3_user_properties_override_generated(self):
        storage = S3StorageConfig(
            warehouse="s3://bucket/prefix",
            region="us-east-1",
            properties={"s3.region": "eu-west-1", "s3.custom": "value"},
        )

        properties = storage.file_io_properties()
        assert properties["s3.region"] == "eu-west-1"
        assert properties["s3.custom"] == "value"

    def test_local_file_io_properties(self):
        storage = LocalStorageConfig(
            warehouse="/tmp/warehouse", properties={"custom": "value"}
        )

        assert storage.file_io_properties() == {
            "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
            "custom": "value",
        }

    def test_local_user_properties_override_generated(self):
        storage = LocalStorageConfig(
            warehouse="/tmp/warehouse",
            properties={"py-io-impl": "custom.FileIO"},
        )

        assert storage.file_io_properties()["py-io-impl"] == "custom.FileIO"


class TestCatalogConfig:
    def test_local_mapping(self):
        config = make_config(
            storage={
                "backend": "local",
                "warehouse": "/tmp/warehouse",
                "properties": {"custom": "value"},
            },
            catalog={
                "name": "warehouse_catalog",
                "type": "sql",
                "uri": "sqlite:////tmp/catalog.db",
                "properties": {"catalog.extra": "yes"},
            },
        )

        assert catalog_config(config) == {
            "type": "sql",
            "warehouse": "/tmp/warehouse",
            "uri": "sqlite:////tmp/catalog.db",
            "catalog.extra": "yes",
            "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
            "custom": "value",
        }

    def test_s3_mapping(self):
        config = make_config(
            storage={
                "warehouse": "s3://bucket/prefix",
                "endpoint": "http://localhost:9000",
                "region": "us-east-1",
                "access_key_id": "key",
                "secret_access_key": "secret",
                "path_style_access": True,
            },
            catalog={"type": "rest", "uri": "http://localhost:8181"},
        )

        assert catalog_config(config) == {
            "type": "rest",
            "warehouse": "s3://bucket/prefix",
            "uri": "http://localhost:8181",
            "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
            "s3.endpoint": "http://localhost:9000",
            "s3.region": "us-east-1",
            "s3.access-key-id": "key",
            "s3.secret-access-key": "secret",
            "s3.force-virtual-addressing": "false",
        }

    def test_uri_is_omitted_when_not_configured(self):
        config = make_config()

        assert "uri" not in catalog_config(config)

    def test_changing_catalog_leaves_storage_properties_unchanged(self):
        first = make_config(
            storage={"warehouse": "s3://bucket/prefix", "region": "us-east-1"},
            catalog={"type": "sql", "uri": "sqlite:////tmp/a.db"},
        )
        second = make_config(
            storage={"warehouse": "s3://bucket/prefix", "region": "us-east-1"},
            catalog={"type": "glue", "properties": {"glue.region": "us-west-2"}},
        )

        first_storage = first.storage.file_io_properties()
        second_storage = second.storage.file_io_properties()

        assert first_storage == second_storage
        assert first.catalog.type != second.catalog.type


class TestStoreConfigValidation:
    def test_default_namespace_and_tables(self):
        config = make_config()

        assert config.namespace == "nativedq"
        assert config.test_table == "test_versions"
        assert config.execution_table == "execution_results"

    def test_custom_values(self):
        config = make_config(
            namespace="analytics.quality",
            test_table="definitions",
            execution_table="executions",
        )

        assert config.namespace == "analytics.quality"
        assert config.test_table == "definitions"
        assert config.execution_table == "executions"

    @pytest.mark.parametrize("name", ["", "1catalog", "bad-name", "with space"])
    def test_invalid_catalog_name(self, name):
        with pytest.raises(ValidationError, match="catalog name"):
            make_config(catalog={"name": name, "type": "sql"})

    @pytest.mark.parametrize("table", ["", "1table", "bad-name", "with space"])
    def test_invalid_table_names(self, table):
        with pytest.raises(ValidationError, match="table name"):
            make_config(test_table=table)

        with pytest.raises(ValidationError, match="table name"):
            make_config(execution_table=table)

    @pytest.mark.parametrize("namespace", ["", "a..b", ".a", "a.", "a.-b", "1a"])
    def test_invalid_namespace(self, namespace):
        with pytest.raises(ValidationError, match="namespace"):
            make_config(namespace=namespace)

    @pytest.mark.parametrize("namespace", ["a", "a.b.c", "_a._b"])
    def test_valid_namespace(self, namespace):
        assert make_config(namespace=namespace).namespace == namespace

    def test_identical_table_names_are_rejected(self):
        with pytest.raises(ValidationError, match="must differ"):
            make_config(test_table="same", execution_table="same")

    def test_warehouse_is_required(self):
        with pytest.raises(ValidationError):
            IcebergArtifactStoreConfig(catalog={"type": "sql"})

    def test_catalog_type_is_required(self):
        with pytest.raises(ValidationError):
            IcebergArtifactStoreConfig(
                storage={"warehouse": "s3://bucket/prefix"}, catalog={}
            )
