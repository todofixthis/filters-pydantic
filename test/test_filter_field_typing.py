"""Static typing cases for filters_pydantic.FilterField, checked by mypy."""

from typing import Annotated, assert_type

import filters as f
from pydantic import BaseModel

from filters_pydantic import FilterField

# mypy runs over ``test`` in strict mode, which reports an unused
# ``# type: ignore``. So each ignore in ``Rejected`` is a test: if mypy stops
# reporting the mismatch on that line, mypy fails on the ignore instead.


class Accepted(BaseModel):
    plain: int = FilterField(f.Int)
    chained: str = FilterField(f.Unicode | f.Strip)
    with_default: int = FilterField(f.Int, default=3)
    none_default: str | None = FilterField(f.Unicode, default=None)
    # ``...`` marks the field as required, so it adds nothing to the type.
    ellipsis_default: int = FilterField(f.Int, default=...)
    # A chain typed ``Any`` gets no check, whatever the annotation says.
    untyped: list[int] = FilterField(f.FilterRepeater(f.Int))
    # mypy ignores ``Annotated`` metadata, so a field that relies on
    # pydantic's coercion has a form it accepts.
    coerced: Annotated[int, FilterField(f.Unicode)]


class Rejected(BaseModel):
    mismatch: int = FilterField(f.Unicode)  # type: ignore[assignment]
    bad_default: int = FilterField(f.Int, default="x")  # type: ignore[assignment]
    none_default: str = FilterField(f.Unicode, default=None)  # type: ignore[assignment]


def test_filter_field_typing_return_types() -> None:
    """The call is typed as the chain's output type, widened by the default's."""
    assert_type(FilterField(f.Int), int)
    assert_type(FilterField(f.Unicode | f.Strip), str)
    assert_type(FilterField(f.Int, default=None), int | None)
    assert_type(FilterField(f.Int, default=...), int)


def test_filter_field_typing_rejected_models_still_build() -> None:
    """A mismatch mypy reports is static only: the model class still builds."""
    assert set(Rejected.model_fields) == {"mismatch", "bad_default", "none_default"}
