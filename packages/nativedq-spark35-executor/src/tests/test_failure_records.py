from nativedq_spark35_executor.strategies import (
    BitMapArrayStrategy,
    BitMapColumnStrategy,
)
from nativedq_spark35_executor.strategies.helpers.build_bitmap import build_bitmap
from nativedq_spark35_executor.strategies.helpers.build_failure_records import (
    FAILURE_COLUMNS,
    build_failure_records,
)
from pyspark.sql import functions as F


def _positive(column: str = "value"):
    return F.col(column) > 0


def _negative(column: str = "value"):
    return F.col(column) < 0


def _records(df, exprs, tests):
    bitmaps = build_bitmap(exprs)
    result_df = df.withColumn("_dq_violations", F.array(*bitmaps))

    def is_failed(index):
        return (
            F.shiftright(
                F.element_at(F.col("_dq_violations"), 1),
                index,
            ).bitwiseAND(1)
            == 1
        )

    return build_failure_records(
        result_df,
        df.columns,
        exprs,
        tests,
        is_failed,
    )


def test_passing_rows_produce_no_records(df, make_test):
    records = _records(
        df,
        [F.col("value") > 0],
        [make_test(_positive, name="positive")],
    )

    assert {row["id"] for row in records.collect()} == {3, 4}


def test_null_and_false_failures_are_distinguishable(df, make_test):
    records = _records(
        df,
        [F.col("value") > 0],
        [make_test(_positive, name="positive")],
    )
    kinds = {
        row["id"]: row["_dq_failure_kind"]
        for row in records.collect()
    }

    assert kinds[3] == "NULL_RESULT"
    assert kinds[4] == "PREDICATE_FALSE"


def test_row_failing_two_tests_produces_two_records(df, make_test):
    records = _records(
        df,
        [F.col("value") > 0, F.col("value") < 0],
        [
            make_test(_positive, name="positive"),
            make_test(_negative, name="negative"),
        ],
    )
    rows = records.where(F.col("id") == 3).collect()

    assert {row["_dq_test_name"] for row in rows} == {"positive", "negative"}


def test_source_values_are_preserved(df, make_test):
    records = _records(
        df,
        [F.col("value") > 0],
        [make_test(_positive, name="positive")],
    )
    [row] = records.where(F.col("id") == 4).collect()

    assert row["value"] == -5
    assert row["category"] is None


def test_plain_tests_leave_rule_identity_empty(df, make_test):
    records = _records(
        df,
        [F.col("value") > 0],
        [make_test(_positive, name="positive")],
    )

    for row in records.collect():
        assert row["_dq_test_index"] == 0
        assert row["_dq_test_name"] == "positive"
        assert row["_dq_test_version"]
        assert row["_dq_rule_id"] is None
        assert row["_dq_rule_location"] is None
        assert row["_dq_severity"] is None
        assert row["_dq_dimension"] is None
        assert row["_dq_description"] is None


def test_no_tests_produces_an_empty_frame(df):
    records = _records(df, [], [])

    assert records.columns == [*df.columns, *FAILURE_COLUMNS]
    assert records.count() == 0


def _two_tests(make_test):
    return [
        make_test(_positive, name="positive"),
        make_test(_negative, name="negative"),
    ]


def test_strategies_do_not_emit_records_by_default(df, make_test):
    for strategy in (BitMapArrayStrategy(), BitMapColumnStrategy()):
        result = strategy.execute(df, _two_tests(make_test))

        assert result.failures_df is None


def test_bitmap_strategies_emit_equivalent_records(df, make_test):
    def normalized(result):
        return sorted(
            (
                row["id"],
                row["_dq_test_index"],
                row["_dq_failure_kind"],
            )
            for row in result.failures_df.collect()
        )

    array_result = BitMapArrayStrategy(emit_failure_records=True).execute(
        df,
        _two_tests(make_test),
    )
    column_result = BitMapColumnStrategy(emit_failure_records=True).execute(
        df,
        _two_tests(make_test),
    )

    assert normalized(array_result) == normalized(column_result)
    assert array_result.failures_df.columns == [*df.columns, *FAILURE_COLUMNS]


def test_enabling_records_keeps_result_df_and_metrics_unchanged(df, make_test):
    tests = _two_tests(make_test)
    off = BitMapArrayStrategy().execute(df, tests, resolve=True)
    on = BitMapArrayStrategy(emit_failure_records=True).execute(
        df,
        tests,
        resolve=True,
    )

    assert off.result_df.columns == on.result_df.columns
    assert [
        row.asDict() for row in off.result_df.orderBy("id").collect()
    ] == [
        row.asDict() for row in on.result_df.orderBy("id").collect()
    ]
    assert [
        (
            item.test.name,
            item.status,
            item.failed_rows,
            item.evaluated_rows,
            item.failed_percentage,
        )
        for item in off.test_results
    ] == [
        (
            item.test.name,
            item.status,
            item.failed_rows,
            item.evaluated_rows,
            item.failed_percentage,
        )
        for item in on.test_results
    ]


def test_strategies_emit_an_empty_frame_without_tests(df):
    for strategy in (
        BitMapArrayStrategy(emit_failure_records=True),
        BitMapColumnStrategy(emit_failure_records=True),
    ):
        result = strategy.execute(df, [])

        assert result.failures_df.columns == [*df.columns, *FAILURE_COLUMNS]
        assert result.failures_df.count() == 0
