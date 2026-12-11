import pytest

from nativedq.definitions.dq_dataset import DQDataset


class TestDQDataset:
    def test_table_identity_generates_sha256(self):
        dataset = DQDataset(
            name="customers",
            database="warehouse",
            schema_name="analytics",
            table_name="customers",
        )

        assert len(dataset.uuid) == 64

    def test_physical_path_generates_sha256(self):
        dataset = DQDataset(
            name="customers",
            physical_path="s3://bucket/warehouse/customers",
        )

        assert len(dataset.uuid) == 64

    def test_same_identity_generates_same_hash(self):
        first = DQDataset(
            name="customers",
            database="warehouse",
            schema_name="analytics",
            table_name="customers",
        )
        second = DQDataset(
            name="customers",
            database="warehouse",
            schema_name="analytics",
            table_name="customers",
        )

        assert first.uuid == second.uuid

    def test_different_table_generates_different_hash(self):
        first = DQDataset(
            name="customers",
            database="warehouse",
            schema_name="analytics",
            table_name="customers",
        )
        second = DQDataset(
            name="orders",
            database="warehouse",
            schema_name="analytics",
            table_name="orders",
        )

        assert first.uuid != second.uuid

    def test_physical_path_takes_precedence_over_table_identity(self):
        first = DQDataset(
            name="customers",
            database="warehouse",
            table_name="customers",
            physical_path="s3://bucket/customers",
        )
        second = DQDataset(
            name="customers",
            database="another_db",
            table_name="orders",
            physical_path="s3://bucket/customers",
        )

        assert first.uuid == second.uuid

    def test_table_identity_ignores_missing_namespace(self):
        first = DQDataset(
            name="customers",
            database="warehouse",
            table_name="customers",
        )
        second = DQDataset(
            name="customers",
            database="warehouse",
            namespace=None,
            table_name="customers",
        )

        assert first.uuid == second.uuid

    def test_other_does_not_affect_identity(self):
        first = DQDataset(
            name="customers",
            database="warehouse",
            schema_name="analytics",
            table_name="customers",
            other={"owner": "team_a"},
        )
        second = DQDataset(
            name="customers",
            database="warehouse",
            schema_name="analytics",
            table_name="customers",
            other={"owner": "team_b"},
        )

        assert first.uuid == second.uuid

    @pytest.mark.parametrize(
        "identity",
        [
            {},
            {"database": "warehouse"},
            {"schema_name": "analytics"},
            {"table_name": "customers"},
        ],
    )
    def test_missing_identity_raises_error(self, identity):
        dataset = DQDataset(name="customers", **identity)

        with pytest.raises(ValueError, match="Cannot generate dataset UUID"):
            dataset.uuid

    def test_empty_physical_path_does_not_count_as_identity(self):
        dataset = DQDataset(name="customers", physical_path="")

        with pytest.raises(ValueError, match="Cannot generate dataset UUID"):
            dataset.uuid

    def test_extra_fields_are_rejected(self):
        with pytest.raises(ValueError):
            DQDataset(
                name="customers",
                database="warehouse",
                table_name="customers",
                unknown_field="value",
            )