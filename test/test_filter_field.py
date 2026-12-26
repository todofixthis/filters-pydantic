"""Tests for filters_pydantic.FilterField."""

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated

import filters as f
import pytest
from pydantic import BaseModel, BeforeValidator, Field, ValidationError
from pydantic.dataclasses import dataclass

from filters_pydantic import FilterField


class Person(BaseModel):
    name: Annotated[str, FilterField(f.Required | f.Unicode | f.NotEmpty)]
    age: Annotated[int, FilterField(f.Required | f.Int | f.Min(0))]
    nickname: Annotated[str | None, FilterField(f.Unicode)] = None


def test_filter_field_pass_applies_chain() -> None:
    """The chain's own transformation reaches the field — pydantic's plain
    ``str`` schema has no such effect, so it must be the chain that produced
    the stripped value.
    """

    class Contact(BaseModel):
        name: Annotated[str, FilterField(f.Unicode | f.Strip)]

    assert Contact(name="  Phoenix  ").name == "Phoenix"


def test_filter_field_pass_coerces_before_pydantic_validates() -> None:
    """A numeric string for an int field is coerced by the chain before
    pydantic's own int schema runs, so it's accepted and yields a real int.
    """
    # Validate via a dict, the way data from an external source (e.g. a
    # JSON request body) would arrive — ``Person(age="7")`` is typed
    # against the annotation and fails mypy even though it's valid here.
    person = Person.model_validate({"name": "Phoenix", "age": "7"})

    assert person.age == 7
    assert isinstance(person.age, int)


def test_filter_field_pass_none_short_circuits_chain() -> None:
    """``None`` passes through a chain with no ``f.Required``, since
    ``BaseFilter`` short-circuits every filter on ``None`` before ``_apply``
    runs.
    """
    person = Person(name="Phoenix", age=1, nickname=None)

    assert person.nickname is None


def test_filter_field_pass_composes_with_field_default() -> None:
    """A ``pydantic.Field`` constraint in the same ``Annotated`` slot still
    applies after the chain runs, rejecting a value the chain alone would
    accept — ``f.Min(0)`` only bounds below, so ``Field(le=10)`` is the one
    stopping ``11``.
    """

    class Config(BaseModel):
        retries: Annotated[int, FilterField(f.Int | f.Min(0)), Field(le=10)] = 3

    assert Config(retries=5).retries == 5

    with pytest.raises(ValidationError):
        Config(retries=11)


def test_filter_field_fail_reports_single_filter_error() -> None:
    """A single chain failure surfaces as one ``value_error`` located at the
    failing field.
    """
    with pytest.raises(ValidationError) as exc_info:
        Person(name="", age=1)

    (error,) = exc_info.value.errors()
    assert error["type"] == "value_error"
    assert error["loc"] == ("name",)


def test_filter_field_fail_reports_none_as_required_violation() -> None:
    """``None`` reaching an ``f.Required`` chain fails as the chain's own
    ``value_error``, not pydantic's unrelated ``string_type`` rejection of
    ``None`` for a plain ``str`` field.
    """
    with pytest.raises(ValidationError) as exc_info:
        Person.model_validate({"name": None, "age": 1})

    (error,) = exc_info.value.errors()
    assert error["type"] == "value_error"
    assert "This value is required." in error["msg"]


def test_filter_field_fail_joins_multiple_chain_errors() -> None:
    """Multiple ``FilterMapper`` sub-key failures collapse into one
    ``value_error`` whose message names every failing sub-key.
    """

    class Point(BaseModel):
        coords: Annotated[
            dict[str, int],
            FilterField(
                f.FilterMapper(
                    {"x": f.Required | f.Int, "y": f.Required | f.Int},
                )
            ),
        ]

    with pytest.raises(ValidationError) as exc_info:
        Point(coords={})

    (error,) = exc_info.value.errors()
    assert error["type"] == "value_error"
    assert "x: This value is required." in error["msg"]
    assert "y: This value is required." in error["msg"]


def test_filter_field_pass_repr_names_the_chain() -> None:
    """A field's ``repr`` names the chain, which pydantic shows from its metadata."""

    class Contact(BaseModel):
        name: str = FilterField(f.Required | f.Unicode | f.NotEmpty)

    field_repr = repr(Contact.model_fields["name"])
    assert "FilterField(" in field_repr
    assert "Required" in field_repr
    assert "NotEmpty" in field_repr


def test_filter_field_fail_propagates_unexpected_exception() -> None:
    """An exception raised inside a filter propagates as itself, rather than
    being reported as a generic pydantic ``value_error``.
    """

    class Boom(f.BaseFilter[object]):
        def _apply(self, value: object) -> object:
            raise RuntimeError("boom")

    class Ticket(BaseModel):
        number: Annotated[int, FilterField(Boom())]

    with pytest.raises(RuntimeError, match="boom"):
        Ticket.model_validate({"number": 1})


def test_filter_field_fail_rejects_none_chain_at_construction() -> None:
    """A ``None`` filter chain is rejected when ``FilterField`` is built, not
    left to crash the first time a field using it is validated.
    """
    with pytest.raises(TypeError, match="filter_chain"):
        FilterField(None)


def test_filter_field_fail_chain_output_mismatched_type_is_pydantic_error() -> None:
    """A chain output that doesn't satisfy the annotated type fails as a
    plain pydantic error, not as a ``value_error`` from the chain.
    """

    # The chain itself passes (``f.Unicode`` accepts anything); it's the
    # output that fails the annotated ``int``.
    class Ticket(BaseModel):
        number: Annotated[int, FilterField(f.Unicode)]

    with pytest.raises(ValidationError) as exc_info:
        Ticket.model_validate({"number": "not-a-number"})

    (error,) = exc_info.value.errors()
    assert error["type"] != "value_error"


def test_filter_field_pass_concurrent_validation_does_not_corrupt_other_calls() -> None:
    """Two threads validating the same field's shared chain at once don't
    clobber each other's result (ADR 005) — every valid input is still
    accepted and every invalid input is still rejected, regardless of what
    other threads are doing concurrently.
    """

    class SlowUnicode(f.BaseFilter[object]):
        """Widens the race window so concurrent full_clean() calls overlap."""

        def _apply(self, value: object) -> object:
            time.sleep(0.005)
            return self._filter(value, f.Unicode)

    class Widget(BaseModel):
        name: Annotated[str, FilterField(SlowUnicode() | f.NotEmpty)]

    def validate(index: int) -> tuple[int, bool]:
        value = "ok" if index % 2 == 0 else ""
        try:
            Widget(name=value)
            return index, True
        except ValidationError:
            return index, False

    with ThreadPoolExecutor(max_workers=40) as executor:
        results = list(executor.map(validate, range(40)))

    for index, passed in results:
        assert passed == (index % 2 == 0), f"input {index} got the wrong result"


def test_filter_field_pass_default_slot_applies_chain() -> None:
    """A chain given in the default slot transforms the field's value."""

    class Contact(BaseModel):
        name: str = FilterField(f.Unicode | f.Strip)

    assert Contact.model_validate({"name": "  Phoenix  "}).name == "Phoenix"


def test_filter_field_fail_default_slot_field_is_required() -> None:
    """A default-slot field with no default is required at runtime."""

    class Contact(BaseModel):
        name: str = FilterField(f.Unicode)

    assert Contact.model_fields["name"].is_required()
    with pytest.raises(ValidationError) as exc_info:
        Contact.model_validate({})

    (error,) = exc_info.value.errors()
    assert error["type"] == "missing"


def test_filter_field_pass_default_skips_chain() -> None:
    """A default makes the field optional, and skips the chain when it is used."""

    class Boom(f.BaseFilter[int]):
        def _apply(self, value: object) -> int:
            raise RuntimeError("boom")

    class Config(BaseModel):
        retries: int = FilterField(Boom, default=3)

    assert Config.model_validate({}).retries == 3


def test_filter_field_fail_default_slot_passes_field_options() -> None:
    """A ``Field()`` option given to ``FilterField`` constrains the chain's output."""

    class Config(BaseModel):
        retries: int = FilterField(f.Int | f.Min(0), le=10, description="Attempts")

    assert Config.model_fields["retries"].description == "Attempts"
    with pytest.raises(ValidationError):
        Config.model_validate({"retries": 11})


def test_filter_field_pass_annotated_order_is_positional() -> None:
    """In ``Annotated``, a validator listed before ``FilterField`` runs after it."""
    calls: list[str] = []

    class Tap(f.BaseFilter[object]):
        def _apply(self, value: object) -> object:
            calls.append("chain")
            return value

    def tap(value: object) -> object:
        calls.append("validator")
        return value

    class Widget(BaseModel):
        name: Annotated[str, BeforeValidator(tap), FilterField(Tap)]

    Widget.model_validate({"name": "x"})

    assert calls == ["chain", "validator"]


def test_filter_field_pass_default_slot_runs_after_annotated_validator() -> None:
    """In the default slot, an annotation's ``BeforeValidator`` runs first."""
    calls: list[str] = []

    class Tap(f.BaseFilter[object]):
        def _apply(self, value: object) -> object:
            calls.append("chain")
            return value

    def tap(value: object) -> object:
        calls.append("validator")
        return value

    # The field is ``object`` because ``Tap`` is ``BaseFilter[object]``: mypy
    # compares the chain's output type with the annotation in the default slot.
    class Widget(BaseModel):
        name: Annotated[object, BeforeValidator(tap)] = FilterField(Tap)

    Widget.model_validate({"name": "x"})

    assert calls == ["validator", "chain"]


def test_filter_field_pass_reused_result_shares_one_validator() -> None:
    """One ``FilterField`` result on two fields gives both the same validator."""
    shared = FilterField(f.Int)

    class Pair(BaseModel):
        left: int = shared
        right: int = shared

    left, right = (Pair.model_fields[name].metadata[0] for name in ("left", "right"))
    assert left is right


def test_filter_field_fail_ellipsis_default_is_required() -> None:
    """``default=...`` leaves the field required, as it does for ``pydantic.Field``."""

    class Contact(BaseModel):
        name: str = FilterField(f.Unicode, default=...)

    assert Contact.model_fields["name"].is_required()
    with pytest.raises(ValidationError) as exc_info:
        Contact.model_validate({})

    assert exc_info.value.errors()[0]["type"] == "missing"


def test_filter_field_pass_default_factory_skips_chain() -> None:
    """A ``default_factory`` supplies the value without running the chain on it."""

    class Boom(f.BaseFilter[list[int]]):
        def _apply(self, value: object) -> list[int]:
            raise RuntimeError("boom")

    class Config(BaseModel):
        ports: list[int] = FilterField(Boom, default_factory=lambda: [80])

    assert Config.model_validate({}).ports == [80]


def test_filter_field_pass_validate_default_runs_chain() -> None:
    """With ``validate_default``, the chain runs on the default too."""

    class Contact(BaseModel):
        name: str = FilterField(
            f.Unicode | f.Strip, default="  Phoenix  ", validate_default=True
        )

    assert Contact.model_validate({}).name == "Phoenix"


def test_filter_field_pass_annotated_default_in_call() -> None:
    """A ``default`` given in the call applies in the ``Annotated`` form too."""

    class Profile(BaseModel):
        nickname: Annotated[str | None, FilterField(f.Unicode, default=None)]

    assert Profile.model_validate({}).nickname is None
    assert Profile.model_validate({"nickname": "Nix"}).nickname == "Nix"


def test_filter_field_pass_nested_in_list() -> None:
    """A chain nested in a ``list`` item's ``Annotated`` runs on every item."""

    class Tags(BaseModel):
        names: list[Annotated[str, FilterField(f.Unicode | f.Strip)]]

    assert Tags.model_validate({"names": [" a ", "b "]}).names == ["a", "b"]


def test_filter_field_pass_pydantic_dataclass() -> None:
    """A pydantic dataclass runs the chain for a default-slot field."""

    @dataclass
    class Point:
        y: int
        x: int = FilterField(f.Int)

    # mypy reads ``x`` as ``int``; the chain is what accepts a string.
    point = Point(y=2, x="1")  # type: ignore[arg-type]

    assert point.x == 1
