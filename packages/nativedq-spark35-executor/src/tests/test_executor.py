from nativedq_spark35_executor.executor import (
    Spark35ExecutorConfig,
    Spark35ExecutorStrategies,
)


def test_emit_failure_records_defaults_to_false(df):
    assert Spark35ExecutorConfig(df=df).emit_failure_records is False


def test_failure_record_flag_reaches_bitmap_strategies(df):
    config = Spark35ExecutorConfig(df=df, emit_failure_records=True)

    for strategy in (
        Spark35ExecutorStrategies.BITMAP_ARRAY,
        Spark35ExecutorStrategies.BITMAP_COLUMN,
    ):
        configured = config.model_copy(update={"strategy": strategy})

        assert configured.get_strategy_object().emit_failure_records is True


def test_failure_record_flag_reaches_direct_resolve(df):
    config = Spark35ExecutorConfig(
        df=df,
        strategy=Spark35ExecutorStrategies.DIRECT_RESOLVE,
        emit_failure_records=True,
    )

    assert config.get_strategy_object().emit_failure_records is True
