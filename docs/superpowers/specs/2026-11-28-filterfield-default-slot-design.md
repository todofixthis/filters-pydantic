# FilterField in a Field's Default Slot

## Why

`phx-filters-pydantic` predates generic typing in `phx-filters`. Because a
chain carried no output type, a field had to repeat its type in an `Annotated`
wrapper:

```python
id: Annotated[int, FilterField(f.Int)]
```

`phx-filters` v4 chains carry their output type, so `FilterField` can sit where
pydantic's own `Field()` sits, in the default slot:

```python
id: int = FilterField(f.Int)
```

This is the form pydantic users already know. mypy also compares the chain's
output type with the annotation, so `id: int = FilterField(f.Unicode)` is a
type error. No `Annotated` form can offer that check. It works only where
the chain's output type is concrete (see Limitations).

## Goals

- `FilterField(chain, **field_kwargs)` works in a field's default slot.
  `field_kwargs` go straight to `pydantic.Field()`, so `default=...`,
  `description=...` and so on work.
- The chain's output type is the call's static return type. That makes an
  annotation the chain can't produce a type error under mypy.
- `Annotated[int, FilterField(f.Int)]` keeps working, unchanged at runtime
  on pydantic 2.2 and later. The floor rises from `pydantic>=2` to
  `pydantic>=2.2` in `pyproject.toml`: on 2.0 and 2.1 a validator placed
  before `FilterField` in the annotation would run before the chain.
- Runtime behaviour is unchanged in both forms: when the chain runs, error
  translation, exception re-raising, and the lock for a shared chain instance
  (ADR 005).

## Non-goals

- Fields without annotations (`id = FilterField(f.Int)`). pydantic rejects
  them at class creation, and type checkers don't treat an unannotated
  attribute as a field.
- Static detection of a missing required field. See Limitations.
- Claims about pyright. This repo doesn't run it, and it can't start in the
  current container (its bundled Node lacks `libatomic.so.1`). Docs name mypy
  only.

## Limitations

The README documents these three:

- **A missing required field isn't caught statically.** pydantic's metaclass
  names only pydantic's own functions as field specifiers. So mypy treats any
  `FilterField(...)` default as a real default, and sees the field as
  optional. pydantic still rejects the omission at runtime ("Field
  required").
- **A chain whose output type is `Any` gets no mismatch check, and the check
  trusts the type a chain declares.** `f.Unicode` declares `str` and passes
  `None` through. The `Any` case covers
  `f.Required`, `f.NoOp`, `f.FilterRepeater(...)` and `f.FilterMapper(...)`,
  so `k: list[int] = FilterField(f.FilterRepeater(f.Int))` passes whatever
  the annotation says.
- **A chain whose output pydantic would coerce, or that is typed wider than
  the field, reports a mismatch that isn't there.**
  `when: datetime = FilterField(f.Unicode | f.Strip)` works at runtime,
  because pydantic coerces the chain's `str`, but mypy reports `[assignment]`.
  So does a custom filter typed `BaseFilter[object]` in the default slot of an
  `int` field. The escape hatch for both is the `Annotated` form, where mypy
  ignores the call's type.

## Approaches

1. **`FilterField` becomes a function returning a `FieldInfo` that carries
   the chain's validator and the `Field()` options (picked).** It builds the
   `FieldInfo` with
   `FieldInfo.from_annotation(Annotated[Any, validator, Field(**field_kwargs)])`.
   It never calls `Field()` and appends to its `metadata`: pydantic's docstring
   says a `FieldInfo` shouldn't be mutated (ADR 009). One callable serves both
   forms: pydantic merges a `FieldInfo` found in `Annotated` metadata the same
   way it merges one found in the default slot. Spikes on pydantic 2.2.1,
   2.11.9 and 2.14.4 confirmed both forms run the chain. The `Annotated` field
   stayed required, and the default-slot field kept `default=7`.
2. **Keep the `FilterField` class for `Annotated`, and add a second callable
   for the default slot.** Same trade-off, but two public names for one job.
   Dropped.
3. **Subclass `pydantic.fields.FieldInfo`.** ADR 001 rejected this: the
   constructor and attributes aren't a stable public API for subclassing.
   Dropped.

## Decided

- The public name stays `FilterField`, now a function. It uses CapWords like
  pydantic's `Field`. It raises `TypeError` for `None`, as the class does
  today.
- The validator object that implements `__get_pydantic_core_schema__` and holds
  the lock becomes private. It is today's `FilterField` class, renamed.
- ADR 009 records the decision, and wins where this doc disagrees with it.
  It supersedes ADR 001,
  and restates the parts of ADR 001 that stand: a before-validator, and one
  `ValueError` per field. ADR 005 (serialise a shared chain) still holds, and
  stays unedited as an accepted ADR. ADR 009 notes that the lock lives
  on the private validator.
- The README and the docs lead with the default-slot form, mention that the
  `Annotated` form still works, and document the Limitations above. The
  thread-safety section covers both forms. In the default slot, each
  `FilterField(...)` call makes its own validator and lock, and reusing one
  call's result across fields shares both, and its `default` too. The README
  needs a default-slot example of the unsafe shape: one chain instance passed
  to two `FilterField` calls.
- The two forms order validators differently, and the README says so. In the
  `Annotated` form, position decides. In the default slot, a `BeforeValidator`
  in the annotation always runs before the chain. A test pins each order.
- `filters-pydantic` #59 is closed by the beta release, whose notes cite it.
  Its other items are done already: the v4 dependency is in place (`>=4.0.0a2`),
  and the `misc` ignore on `PydanticModel` has gone. The `__version__` bump
  belongs to the release, not to this change.

### Calls made on the builder's behalf

These are open to correction:

- **Signature:** two overloads, with a separate type variable for the default:

  ```python
  @overload
  def FilterField[T, D](
      filter_chain: FilterCompatible[T], *, default: D, **field_kwargs: Any
  ) -> T | D: ...
  @overload
  def FilterField[T](filter_chain: FilterCompatible[T], **field_kwargs: Any) -> T: ...
  ```

  - The default widens the return type to `T | D`, so the annotation check
    catches a bad default: `int = FilterField(f.Int, default="x")` reports
    `[assignment]`. A `None` default passes exactly where the annotation
    admits `None`.
  - Two shapes that look right don't work, and the tests must rule them out:
    - `default: T` with an unset sentinel solves `T` from the default, so
      `default=3` breaks against `f.Int` and `default=None` can't be inferred.
    - Overloads with `*, default: T` type-check but check nothing, because
      `**field_kwargs: Any` takes a rejected `default` through the other
      overload.
    The reviewer verified all three under strict mypy.
  - `default_factory` and the other `Field()` options pass through untyped.
    Mirroring `Field`'s roughly 30 parameters, or an `Unpack[TypedDict]` of
    them, would drift with each pydantic release. The cost is that a misspelt
    option passes mypy, and pydantic only warns about it at runtime.
- **Return type:** the overloads carry the deliberate type lie, the same one
  `pydantic.Field` tells. The implementation is not generic,
  `(filter_chain: FilterCompatible[Any], **field_kwargs: Any) -> Any`, and
  returns the `FieldInfo` without a cast. Strict mypy rejects an `Annotated`
  argument to `from_annotation`, so that call carries a
  `# type: ignore[arg-type]` with a comment saying why. A comment on the overloads says
  why they claim the chain's output type.
- **Representation:** the private validator gets a `__repr__` naming its chain,
  in place of `__str__`, because `model_fields` shows each metadata object's
  `repr()`. The test that asserts on `str(FilterField(...))` becomes one that
  asserts the chain shows up in the field's `repr`.

## Left to the builder

- Where `assert_type` cases and the negative cases live. Tests must prove that
  mypy reports each mismatch, for example with a `# type: ignore[assignment]`
  that strict mypy's `warn_unused_ignores` would report if the error
  disappeared. They need at least:
  - negative cases: `int = FilterField(f.Unicode)`,
    `int = FilterField(f.Int, default="x")` and
    `str = FilterField(f.Unicode, default=None)`;
  - positive cases: `int = FilterField(f.Int, default=3)` and
    `str | None = FilterField(f.Unicode, default=None)`.

  The positive `None` case is what fails the broken sentinel shape, and the
  `default="x"` negative case is what fails the broken overload shape.
- Whether the release notes count the class-to-function change as breaking.
  The notes list what stops working either way, all unlikely in a 1.0.0a1
  user's code:
  - `isinstance(x, FilterField)`;
  - reading `.filter_chain`;
  - the output of `str(FilterField(...))`;
  - `FilterField` used as a type annotation;
  - code that expects the call to return the validator object rather than a
    `FieldInfo`.
