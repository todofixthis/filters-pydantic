"""Applies a phx-filters chain to a pydantic model field."""

import threading
from types import EllipsisType
from typing import Annotated, Any, overload

import filters as f
from pydantic import Field, GetCoreSchemaHandler
from pydantic.fields import FieldInfo
from pydantic_core import core_schema

__all__ = ["FilterField"]


class _FilterChainValidator:
    """Runs a filters chain as a pydantic before-validator.

    ``FilterField`` creates one per call and puts it in the metadata of
    the ``FieldInfo`` it returns.
    """

    def __init__(self, filter_chain: f.FilterCompatible[Any]) -> None:
        """
        Args:
            filter_chain: Applied to the incoming value before pydantic
                validates it against the field's annotated type.

        Raises:
            TypeError: If ``filter_chain`` is ``None`` — a valid value for
                ``FilterCompatible`` elsewhere in phx-filters (e.g. an
                unfiltered ``FilterMapper`` key), but never a sensible chain
                for a field to run.
        """
        if filter_chain is None:
            raise TypeError("filter_chain must not be None")
        self.filter_chain = filter_chain

        # A pre-built chain instance is shared across every validation of
        # this field; phx-filters mutates it in place to route errors, so
        # concurrent validations must be serialised (ADR 005). A callable or
        # filter class resolves a new instance per call and needs no lock,
        # provided it builds every filter itself: one that returns or extends
        # an existing chain shares that chain's filters, unlocked.
        self._lock = (
            threading.RLock() if isinstance(filter_chain, f.BaseFilter) else None
        )

    def __repr__(self) -> str:
        # Named for the public function: pydantic shows this in a field's
        # ``repr``, where the private class name would identify nothing.
        return f"FilterField({self.filter_chain})"

    def __get_pydantic_core_schema__(
        self,
        source_type: Any,
        handler: GetCoreSchemaHandler,
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_before_validator_function(
            self._run_filter_chain,
            handler(source_type),
        )

    def _run_filter_chain(self, value: Any) -> Any:
        """Runs the filter chain, raising on failure.

        Returns:
            The chain's cleaned value.

        Raises:
            ValueError: If the chain rejects ``value`` as invalid.
            Exception: Whatever a filter itself raised, if the failure was
                an unexpected exception rather than a validation rejection —
                ``BaseFilter.apply`` catches every exception internally, so
                without this it would otherwise be misreported as a generic
                ``value_error`` with the real cause discarded.
        """
        if self._lock is None:
            return self._apply_filter_chain(value)

        with self._lock:
            return self._apply_filter_chain(value)

    def _apply_filter_chain(self, value: Any) -> Any:
        runner = f.FilterRunner(self.filter_chain, value, capture_exc_info=True)
        if runner.is_valid():
            return runner.cleaned_data

        if runner.has_exceptions:
            _, exc, tb = runner.exc_info[0]
            raise exc.with_traceback(tb)

        messages = [
            f"{key}: {message['message']}" if key else message["message"]
            for key, key_messages in runner.get_errors().items()
            for message in key_messages
        ]
        raise ValueError("; ".join(messages))


# The overloads claim the chain's output type, as ``pydantic.Field`` claims
# its default's, so that a type checker compares it with the field's
# annotation. ``default`` has a type variable of its own: typed as ``T``,
# either the checker solves ``T`` from the default, or ``**field_kwargs``
# swallows a rejected one (ADR 009). ``...`` gets an overload of its own, ahead
# of that one: it marks the field as required, so it is no part of the type.
@overload
def FilterField[T](
    filter_chain: f.FilterCompatible[T], *, default: EllipsisType, **field_kwargs: Any
) -> T: ...
@overload
def FilterField[T, D](
    filter_chain: f.FilterCompatible[T], *, default: D, **field_kwargs: Any
) -> T | D: ...
@overload
def FilterField[T](filter_chain: f.FilterCompatible[T], **field_kwargs: Any) -> T: ...
def FilterField(filter_chain: f.FilterCompatible[Any], **field_kwargs: Any) -> Any:
    """Runs a filters chain as a pydantic field's validation logic.

    Use it where ``pydantic.Field`` goes, as the field's default::

        name: str = FilterField(f.Required | f.Unicode | f.NotEmpty)

    The chain runs before pydantic's own validation of the annotated type,
    so its output still has to satisfy that type. A type checker compares
    the chain's output type with the annotation.

    It also works as ``Annotated`` metadata, where a type checker makes no
    such comparison::

        Name = Annotated[str, FilterField(f.Required | f.Unicode | f.NotEmpty)]

    Args:
        filter_chain: Applied to the incoming value before pydantic
            validates it against the field's annotated type.
        **field_kwargs: Passed to ``pydantic.Field``, e.g. ``default`` or
            ``description``. Give ``default`` by keyword: unlike
            ``pydantic.Field``, ``FilterField`` takes no positional default.

    Returns:
        A ``pydantic.fields.FieldInfo`` carrying the chain's validator.

    Raises:
        TypeError: If ``filter_chain`` is ``None``.
    """
    validator = _FilterChainValidator(filter_chain)

    # Built with ``from_annotation``, never by appending to a ``Field()``'s
    # metadata: pydantic says a ``FieldInfo`` shouldn't be mutated (ADR 009).
    return FieldInfo.from_annotation(
        # pydantic types this parameter as ``type[Any]``, but accepts an
        # ``Annotated`` form at runtime.
        Annotated[Any, validator, Field(**field_kwargs)]  # type: ignore[arg-type]
    )
