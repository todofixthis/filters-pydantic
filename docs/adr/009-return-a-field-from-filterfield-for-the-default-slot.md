---
status: Accepted
date: 2026-12-26
scope: [pyproject.toml, src/filters_pydantic/__init__.py, src/filters_pydantic/_filter_field.py, test/test_filter_field.py, README.rst, docs/index.rst]
summary: "FilterField is a function returning a pydantic FieldInfo that carries the chain's before-validator, built with FieldInfo.from_annotation and never by subclassing or mutating a FieldInfo, so it works in a field's default slot (`id: int = FilterField(f.Int)`, where mypy compares the chain's output type with the annotation) and in Annotated metadata alike; the validator class is private, `default` takes a type variable of its own, the pydantic floor is 2.2, and filters errors still become one ValueError per field."
revisit-when: pydantic changes or removes FieldInfo.from_annotation, or stops applying a FieldInfo's metadata as a field's validators; pydantic lets a third-party callable act as a dataclass_transform field specifier; phx-filters changes the output type its chains declare, for example by modelling `None` pass-through; a pyright user reports the annotation check misbehaving; a consumer needs filters' individual error codes from a model's ValidationError.
---

# 009: Return a Field from FilterField for the Default Slot

## Context

[ADR 001][] attached [`FilterField`][] as `Annotated` metadata because, when it
was written, a `phx-filters` chain carried no output type. A field had to state
its type beside the chain:

```python
id: Annotated[int, FilterField(f.Int)]
```

`phx-filters` v4 made every filter generic over its output type, so
[`FilterCompatible`][]`[T]` now tells a type checker what a chain produces.
That removes ADR 001's premise, and [#59][] asked what the package should do
about it. The `Annotated` form has two costs the premise used to excuse:

- It is longer than the `name: type = Field(...)` form pydantic users know.
- A type checker ignores `Annotated` metadata (PEP 593), so it can never
  compare the chain's output type with the annotation.
  `Annotated[int, FilterField(f.Unicode)]` passes mypy. At runtime pydantic
  coerces the chain's `str` to `int` where it can, and rejects it otherwise.

Two facts about pydantic bound the options. Its metaclass rejects a class
attribute with no annotation. And it names only its own functions as
[field specifiers][], so a type checker treats any other call in the default
slot as an ordinary default value.

## Options

Options 2, 3 and 4 share one cost, so it does not rank them against each
other: mypy sees a required field declared in the default slot as optional,
because `FilterField` is not a field specifier. pydantic still rejects the
missing value at runtime. Option 1 does not pay this cost, and Decision weighs
it.

### Option 1: Do nothing

Keep `FilterField` as a class used only in `Annotated` metadata.

**Pros:** Rests on `__get_pydantic_core_schema__` alone, pydantic's documented
hook for custom metadata. mypy sees a missing required field.
**Cons:** Keeps both costs above.
**Risks:** None.

### Option 2: A function returning a `FieldInfo` built by `FieldInfo.from_annotation` (Accepted)

```python
id: int = FilterField(f.Int)
```

`FilterField(chain, **field_kwargs)` returns
`FieldInfo.from_annotation(Annotated[Any, validator, Field(**field_kwargs)])`.
Its overloads declare the chain's output type as the return type, the same
deliberate type lie [`pydantic.Field`][] tells. The validator is the class that
ADR 001 describes, made private.

**Pros:** pydantic merges the returned `FieldInfo` whether it finds it in the
default slot or in `Annotated` metadata, so one callable serves both forms and
existing `Annotated` code keeps working. `default=` and the other `Field()`
options pass through.
**Cons:** The check is only as good as the chain's declared type. A chain
whose output type is `Any` (`f.Required`, `f.FilterMapper`,
`f.FilterRepeater`) gets none. A chain whose output pydantic would coerce to
the field's type reports a mismatch although the field works:
`when: datetime = FilterField(f.Unicode | f.Strip)`.
**Risks:** pydantic documents `from_annotation` but says it is "used
internally", and types its parameter as `type[Any]`, so strict mypy needs a
suppression on the call. A pydantic release could change it.

### Option 3: A `FieldInfo` subclass

ADR 001 rejected this as its Option 1: `FieldInfo`'s constructor and attributes
are not a stable API for subclassing.

**Pros:** `isinstance(x, FilterField)` keeps working.
**Cons:** Needs a validator wired in separately, because `FieldInfo` has no
hook for one.
**Risks:** pydantic's docstring says a `FieldInfo` "shouldn't be instantiated
directly, nor mutated", so a subclass can break on any minor release.

### Option 4: Keep the class, and add a second callable for the default slot

**Pros:** Nothing about the existing class changes.
**Cons:** Two public names for one job, and every reader has to learn which
goes where.
**Risks:** The two drift apart.

### Option 5: Fields with no annotation, on the package's own model base class

```python
id = FilterField(f.Int)
```

**Pros:** The type is written nowhere twice.
**Cons:** Needs a metaclass that writes annotations before pydantic's metaclass
reads them. A type checker doesn't treat an unannotated attribute as a field,
so the model's constructor loses it.
**Risks:** Depends on the order in which pydantic's metaclass reads a class
body.

### Option 6: A class decorator that installs `field_validator`s

ADR 001 rejected `@filter_fields(name=chain)` as its Option 3: it splits a
field's type from its chain, and nothing checks the decorator's keys against
the class body.

**Pros:** The annotation stays bare.
**Cons:** No type checker compares a keyword argument with a field's
annotation, so it gives no mismatch check either.
**Risks:** A field renamed in one place silently loses its chain.

## Decision

Adopt Option 2. Options 2 and 4 are the only ones that give the mismatch
check without subclassing or changing a `FieldInfo`:
`id: int = FilterField(f.Unicode)` is an `[assignment]` error under mypy.
Option 2 does it with one public name.

The trade against Option 1 is a static check gained for one lost: the
annotation check, for mypy seeing a missing required field. It is acceptable
for two reasons. `FilterField` exists to clean untrusted input, which reaches
a model through `model_validate`, where no checker sees which fields are
present. And the `Annotated` form keeps working, so a model built by keyword
in code can keep the required-field check, and a field that relies on
pydantic's coercion has a form mypy accepts.

Build the `FieldInfo` with `from_annotation`, and never by calling `Field()`
and appending to its `metadata`. Appending works on pydantic 2.14.4, but it
mutates a `FieldInfo`, which pydantic's docstring warns against.
`from_annotation` reaches the same result through a classmethod pydantic
documents.

Raise the dependency floor from `pydantic>=2` to `pydantic>=2.2`. On pydantic
2.0 and 2.1, a `FieldInfo` inside `Annotated` metadata loses its position, so
in `Annotated[str, BeforeValidator(bv), FilterField(chain)]` `bv` runs before
the chain, the reverse of what the class does. From 2.2 the order matches.
`from_annotation` runs without warnings in both forms on 2.2.1, 2.11.9 and
2.14.4.

The default takes a type variable of its own, and the call returns `T | D`:

```python
@overload
def FilterField[T, D](
    filter_chain: FilterCompatible[T], *, default: D, **field_kwargs: Any
) -> T | D: ...
@overload
def FilterField[T](filter_chain: FilterCompatible[T], **field_kwargs: Any) -> T: ...
```

Two shapes that look equivalent are wrong. Typing `default` as `T` with an
unset sentinel makes mypy solve `T` from the default, so `default=None` can't
be inferred. Typing it as `T` in an overload checks nothing, because
`**field_kwargs: Any` takes a rejected `default` through the other overload.

What ADR 001 decided about validation stands. The validator's
`__get_pydantic_core_schema__` returns
`core_schema.no_info_before_validator_function`, so the chain runs before
pydantic validates or coerces its output to the annotated type. The annotated
type is the safety net and drives the JSON schema. On failure the validator
raises one `ValueError` joining every message from
`FilterRunner.get_errors()`, each prefixed with its sub-key where it has one.
Filters' error codes are not surfaced in the `ValidationError`. A consumer
that needs them inspects a `FilterRunner` directly.

## Consequences

- This ADR supersedes ADR 001.
- `FilterField` is a function, so `isinstance(x, FilterField)`,
  `.filter_chain`, `str(FilterField(...))` and `FilterField` as a type
  annotation stop working. The release notes list them.
- `FilterField(None)` still raises `TypeError`, although mypy accepts it:
  `FilterCompatible` admits `None`.
- A chain output that pydantic can't fit to the annotation fails as a pydantic
  error naming the annotation's type, not as the chain's `ValueError`.
- `FilterField` composes with other `Annotated` metadata, but the two forms
  order validators differently. In the `Annotated` form, position decides, as
  it does for the class. In
  the default slot, pydantic applies the default's metadata first, so a
  `BeforeValidator` in the annotation always runs before the chain.
- The lock [ADR 005][] requires lives on the private validator. Each
  `FilterField(...)` call makes its own validator and lock. Reusing one call's
  result for several fields shares both, and the call's `default` and other
  options too. The default slot has no counterpart to an `Annotated` type
  alias, so the README's
  thread-safety section needs a default-slot example of the unsafe shape: one
  chain instance passed to two `FilterField` calls.
- The README and docs lead with the default-slot form, and state the three
  limits: a missing required field is caught only at runtime, an `Any` chain
  gets no check, and a chain whose output pydantic would coerce, or that is
  typed wider than its field, needs the `Annotated` form.
- The check trusts the type a chain declares. `f.Unicode` declares `str` and
  passes `None` through, so `name: str = FilterField(f.Unicode)` passes mypy
  and rejects `None` at runtime.
- The other `Field()` options pass through untyped, so mypy accepts a misspelt
  one, and pydantic only warns about it at runtime.
- CI's `lowest-pydantic` job in `.github/workflows/project.yml` runs the test
  suite on the lowest pydantic this package allows, so the tests pin the
  `Annotated` order on the floor as well as on the locked version. Moving the
  floor means moving that job's version with it.
- The claims about type checking hold for mypy, which this project runs.
  pyright is unverified.
- Tests keep the default's typing honest with a positive case,
  `str | None = FilterField(f.Unicode, default=None)`, and a negative one,
  `int = FilterField(f.Int, default="x")`. Each fails one of the two wrong
  shapes above.

[#59]: https://github.com/todofixthis/filters-pydantic/issues/59
[ADR 001]: 001-filterfield-as-annotated-metadata.md
[ADR 005]: 005-serialise-shared-filter-chains.md
[field specifiers]: https://typing.python.org/en/latest/spec/dataclasses.html#field-specifiers
[`FilterCompatible`]: https://github.com/todofixthis/filters/blob/develop/src/filters/base.py
[`FilterField`]: ../../src/filters_pydantic/_filter_field.py
[`pydantic.Field`]: https://docs.pydantic.dev/latest/api/fields/#pydantic.fields.Field
