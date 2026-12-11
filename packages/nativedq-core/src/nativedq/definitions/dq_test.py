
from functools import partial
import hashlib
from inspect import Parameter, signature
import inspect
from typing import Any, Callable

from pydantic import BaseModel, computed_field, model_validator

from nativedq.models import (
    DQTestCall,
    DQTestCallParameter,
    DQTestParameter,
)


class DQTest(BaseModel):
    func: Callable

    name: str | None = None
    description: str | None = None
    target_engine: str | None = None

    def _handle_test_name(self) -> str:
        func = self.func

        while isinstance(func, partial):
            func = func.func

        return self.name or getattr(
            func, "__name__", type(func).__name__
        )

    def _handle_test_description(self) -> str | None:
        func = self.func

        while isinstance(func, partial):
            func = func.func

        return self.description or getattr(func, "__doc__", None)

    def _test_version(self) -> str:
        payload = (
            inspect.getsource(self.func)
            + str(inspect.signature(self.func))
            + repr({
                name: getattr(self, name)
                for name in type(self).model_fields
                if name != "func"
            })
        )

        return hashlib.sha256(payload.encode()).hexdigest()

    def _implementation_path(self) -> str:
        module = getattr(self.func, "__module__", type(self.func).__module__)
        qualname = getattr(
            self.func,
            "__qualname__",
            getattr(self.func, "__name__", type(self.func).__qualname__),
        )

        return f"{module}.{qualname}"

    @computed_field
    @property
    def version(self) -> str:
        """Stable version identifier derived from this definition."""
        return self._test_version()

    @computed_field
    @property
    def test_parameters(self) -> list[DQTestParameter]:
        return [
            DQTestParameter(
                name=name,
                annotation=param.annotation,
                default=None if param.default is Parameter.empty else param.default,
            )
            for name, param in signature(self.func).parameters.items()
        ]
    
    @model_validator(mode="after")
    def validate(self) -> "DQTest":
        self.name = self._handle_test_name()
        self.description = self._handle_test_description()
        return self

    def __call__(
        self,
        *args: Any,
        maximum_accepted_error_percentage: float | None = None,
        **kwargs: Any,
    ) -> DQTestCall:
        bound = signature(self.func).bind(*args, **kwargs)
        bound.apply_defaults()

        return DQTestCall(
            func_callable=self.func,
            parameters=[
                DQTestCallParameter(name=name, value=value)
                for name, value in bound.arguments.items()
            ],
            maximum_accepted_error_percentage=maximum_accepted_error_percentage,
        )

    # @computed_field
    @property
    def literal_implementation(self) -> str:
        """Return the literal source code of the test implementation."""

        func = self.func

        while isinstance(func, partial):
            func = func.func

        try:
            return inspect.getsource(func)
        except (OSError, TypeError) as exc:
            raise ValueError(
                f"Cannot retrieve source code for test '{self.name}'."
            ) from exc


    @computed_field
    @property
    def implementation_path(self)->str:
        return self._implementation_path()