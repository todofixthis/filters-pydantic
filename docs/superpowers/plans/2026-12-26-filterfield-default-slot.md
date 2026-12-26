# FilterField in the Default Slot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `id: int = FilterField(f.Int)` works in a pydantic field's default slot, mypy compares the chain's output type with the annotation, and `Annotated[int, FilterField(f.Int)]` keeps working.

**Architecture:** `FilterField` becomes a function. It returns `FieldInfo.from_annotation(Annotated[Any, validator, Field(**field_kwargs)])`, where `validator` is today's `FilterField` class renamed `_FilterChainValidator`. Two overloads declare the chain's output type as the return type. Completed pre-work, already committed on the branch: ADR 009 (supersedes ADR 001) and the design doc.

**Tech Stack:** Python 3.12+ (PEP 695 syntax), pydantic `>=2.2,<3`, phx-filters `>=4.0.0a2,<5`, mypy strict, pytest, Sphinx.

**Spec:** `docs/superpowers/specs/2026-11-28-filterfield-default-slot-design.md`. `docs/adr/009-return-a-field-from-filterfield-for-the-default-slot.md` wins where the two disagree.

**Worktree:** `/Users/phx/Dev/filters-pydantic` (branch: `feature/filterfield-default-slot`). This is the main checkout, not a linked worktree. Prefix every command with `cd /Users/phx/Dev/filters-pydantic &&`.

## Global Constraints

- Build the `FieldInfo` with `FieldInfo.from_annotation`. Never call `Field()` and append to its `metadata`, and never subclass `FieldInfo` (ADR 009).
- `default` takes its own type variable `D`; the call returns `T | D`. Never type `default` as `T`.
- Runtime behaviour of the validator is unchanged: before-validator, one `ValueError` per field, captured exceptions re-raised, an `RLock` only for a `BaseFilter` instance (ADR 005).
- `FilterField(None)` raises `TypeError("filter_chain must not be None")`.
- Dependency floor: `pydantic>=2.2,<3`. Keep `phx-filters>=4.0.0a2,<5`. Don't change `__version__`.
- Docs and docstrings name mypy only; make no claim about pyright.
- Commit with `uv run git commit` through the `phx:creative-commits` skill, and `git push` after each commit.
- Test docstrings: one sentence on one line (`.agents/rules/testing.md`). Comments go on the line before the code, except `# type: ignore[...]`, which trails.
- Docstrings: Google format, 80 columns. One admonition per docs section (`.agents/rules/`).
- Prose in `README.rst` and `docs/index.rst`: NZ English, written to the `phx:technical-writing` skill.

## Review Focus

1. A required default-slot field left out of the input: pydantic reports `missing` at runtime. Test in Task 1.
2. A `default` given to `FilterField`: the field is optional, and the default is returned without running the chain. Test in Task 1.
3. A `BeforeValidator` beside `FilterField`: order is positional in `Annotated`, and validator-first in the default slot. Tests in Task 1.
4. One `FilterField(...)` result assigned to two fields: both fields share one validator, and so one lock. Test in Task 1.
5. `default=None` on a field whose annotation admits `None`: mypy accepts it. Case in Task 2.

---

### Task 1: `FilterField` function and private validator

**Files:**
- Modify: `src/filters_pydantic/_filter_field.py`
- Modify: `pyproject.toml` (`"pydantic>=2,<3"` → `"pydantic>=2.2,<3"`), then `uv.lock` via `uv lock`
- Test: `test/test_filter_field.py`

**Interfaces:**
- Produces: `FilterField` (signature below), importable from `filters_pydantic`. `_FilterChainValidator` stays private: `__all__` is still `["FilterField"]`.

- [ ] **Step 1: Note the test count**

Run: `cd /Users/phx/Dev/filters-pydantic && uv run pytest --collect-only -q | tail -1`
Expected: `24 tests collected`. It must be higher after this task.

- [ ] **Step 2: Write the failing tests**

Add to `test/test_filter_field.py`. Import `BeforeValidator` from `pydantic`. Each test defines its models inline.

```python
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
    """A default makes the field optional and is returned without running the chain."""

    class Boom(f.BaseFilter[int]):
        def _apply(self, value: object) -> int:
            raise RuntimeError("boom")

    class Config(BaseModel):
        retries: int = FilterField(Boom, default=3)

    assert Config.model_validate({}).retries == 3


def test_filter_field_fail_default_slot_passes_field_options() -> None:
    """A ``Field()`` option given to ``FilterField`` still constrains the chain's output."""

    class Config(BaseModel):
        retries: int = FilterField(f.Int | f.Min(0), le=10, description="Attempts")

    assert Config.model_fields["retries"].description == "Attempts"
    with pytest.raises(ValidationError):
        Config.model_validate({"retries": 11})


def test_filter_field_pass_annotated_order_is_positional() -> None:
    """In ``Annotated``, a validator listed before ``FilterField`` runs after the chain."""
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
    """In the default slot, a ``BeforeValidator`` in the annotation runs before the chain."""
    # Same ``Tap`` and ``tap`` as the test above, with:
    #     name: Annotated[str, BeforeValidator(tap)] = FilterField(Tap)
    # assert calls == ["validator", "chain"]


def test_filter_field_pass_reused_result_shares_one_validator() -> None:
    """One ``FilterField`` result on two fields gives both the same validator, so one lock."""
    shared = FilterField(f.Int)

    class Pair(BaseModel):
        left: int = shared
        right: int = shared

    left, right = (Pair.model_fields[name].metadata[0] for name in ("left", "right"))
    assert left is right
```

Write `test_filter_field_pass_default_slot_runs_after_annotated_validator` out in full; the comment above gives its two differences.

Replace `test_filter_field_pass_str_names_the_chain` with:

```python
def test_filter_field_pass_repr_names_the_chain() -> None:
    """A field's ``repr`` names the chain, which pydantic shows from its metadata."""

    class Contact(BaseModel):
        name: str = FilterField(f.Required | f.Unicode | f.NotEmpty)

    field_repr = repr(Contact.model_fields["name"])
    assert "FilterField(" in field_repr
    assert "Required" in field_repr
    assert "NotEmpty" in field_repr
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd /Users/phx/Dev/filters-pydantic && uv run pytest test/test_filter_field.py -q 2>&1 | tail -15`
Expected: the new tests FAIL (`PydanticUserError` or `PydanticSchemaGenerationError` at class creation, since the class is not a valid default). Existing `Annotated` tests still pass.

- [ ] **Step 4: Implement**

In `src/filters_pydantic/_filter_field.py`:

- Rename the class to `_FilterChainValidator`. Keep `__init__` (with its `None` check and lock), `__get_pydantic_core_schema__`, `_run_filter_chain` and `_apply_filter_chain` as they are. Replace `__str__` with `__repr__` returning `f"FilterField({self.filter_chain})"`. Give the class a one-line summary docstring plus a sentence saying that `FilterField` creates it; move the user-facing explanation to the function.
- Add the function with these signatures. `FilterCompatible` comes from `filters`; `FieldInfo` from `pydantic.fields`.

```python
# The overloads claim the chain's output type, as `pydantic.Field` claims its
# default's, so that a type checker compares it with the field's annotation.
# `default` has a type variable of its own: typed as `T`, either the checker
# solves `T` from the default, or `**field_kwargs` swallows a rejected one
# (ADR 009).
@overload
def FilterField[T, D](
    filter_chain: f.FilterCompatible[T], *, default: D, **field_kwargs: Any
) -> T | D: ...
@overload
def FilterField[T](filter_chain: f.FilterCompatible[T], **field_kwargs: Any) -> T: ...
def FilterField(filter_chain: f.FilterCompatible[Any], **field_kwargs: Any) -> Any:
```

  The body builds `_FilterChainValidator(filter_chain)` and returns `FieldInfo.from_annotation(Annotated[Any, validator, Field(**field_kwargs)])`. That call needs `# type: ignore[arg-type]`, with a comment on the line before: pydantic types the parameter as `type[Any]` but accepts an `Annotated` form at runtime. If ruff reports `N802` for the CapWords function name, add `# noqa: N802` on each `def` line, with a comment before the first saying it matches `pydantic.Field`.
- Function docstring (Google format): lead with the default-slot form, `name: str = FilterField(f.Required | f.Unicode | f.NotEmpty)`; say `field_kwargs` go to `pydantic.Field`; say the `Annotated` form works too; keep the sentence that the chain runs before pydantic validates the annotated type; `Raises: TypeError` for `None`.

In `pyproject.toml`, change `"pydantic>=2,<3"` to `"pydantic>=2.2,<3"`, then run `cd /Users/phx/Dev/filters-pydantic && uv lock`.

- [ ] **Step 5: Run the checks**

Run: `cd /Users/phx/Dev/filters-pydantic && uv run pytest -q 2>&1 | tail -3 && uv run mypy src test && uv run ruff check && uv run black --check .`
Expected: all tests pass, with the count above 24; mypy reports `Success`; ruff and black clean.

- [ ] **Step 6: Commit**

Run `git status` to catch any related unstaged or untracked files (e.g. lock files after dependency changes), then use the `creative-commits` skill. `uv.lock` belongs in this commit.

---

### Task 2: Typing cases

**Files:**
- Create: `test/test_filter_field_typing.py`

**Interfaces:**
- Consumes: `FilterField` from Task 1.

mypy runs over `test` in strict mode, which includes `warn_unused_ignores`. So a `# type: ignore[assignment]` on a line mypy accepts is itself an error: that is what makes each negative case a test.

- [ ] **Step 1: Write the cases**

Module docstring: `"""Static typing cases for filters_pydantic.FilterField, checked by mypy."""`, followed by a comment explaining the `warn_unused_ignores` mechanism above.

```python
class Accepted(BaseModel):
    plain: int = FilterField(f.Int)
    chained: str = FilterField(f.Unicode | f.Strip)
    with_default: int = FilterField(f.Int, default=3)
    none_default: str | None = FilterField(f.Unicode, default=None)
    # A chain typed `Any` gets no check, whatever the annotation says.
    untyped: list[int] = FilterField(f.FilterRepeater(f.Int))
    # mypy ignores `Annotated` metadata, so pydantic's coercion has a form.
    coerced: Annotated[int, FilterField(f.Unicode)]


class Rejected(BaseModel):
    mismatch: int = FilterField(f.Unicode)  # type: ignore[assignment]
    bad_default: int = FilterField(f.Int, default="x")  # type: ignore[assignment]
    none_default: str = FilterField(f.Unicode, default=None)  # type: ignore[assignment]


def test_filter_field_typing_return_types() -> None:
    """The call's static type is the chain's output type, widened by the default's."""
    assert_type(FilterField(f.Int), int)
    assert_type(FilterField(f.Unicode | f.Strip), str)
    assert_type(FilterField(f.Int, default=None), int | None)


def test_filter_field_typing_rejected_models_still_build() -> None:
    """A mismatch mypy reports is a static error only: the model class still builds."""
    assert set(Rejected.model_fields) == {"mismatch", "bad_default", "none_default"}
```

`assert_type` comes from `typing`. If mypy infers a different spelling for a union (`int | str` ordering), match what `reveal_type` prints.

- [ ] **Step 2: Run mypy and prove each negative case bites**

Run: `cd /Users/phx/Dev/filters-pydantic && uv run mypy src test`
Expected: `Success`.

Then prove the mechanism: in `src/filters_pydantic/_filter_field.py`, temporarily change the first overload's `default: D` to `default: T` and its return to `-> T`. Run mypy again.
Expected: an `unused-ignore` error on `bad_default`. Revert the change with `git checkout -- src/filters_pydantic/_filter_field.py` and confirm mypy reports `Success` again.

- [ ] **Step 3: Run the tests**

Run: `cd /Users/phx/Dev/filters-pydantic && uv run pytest -q 2>&1 | tail -2 && uv run ruff check && uv run black --check .`
Expected: all pass.

- [ ] **Step 4: Commit**

Run `git status` to catch any related unstaged or untracked files (e.g. lock files after dependency changes), then use the `creative-commits` skill.

---

### Task 3: README and docs

**Files:**
- Modify: `README.rst` (Getting Started through the `filters#175` paragraph; the two `FilterField` mentions in the later sections stay true and stay as they are, apart from any that say "class" or "instance")
- Modify: `docs/index.rst` (the same passage; it mirrors the README's text, so make the same edits)
- Check: `docs/api.rst` needs no edit; `automodule` documents the function.

**Interfaces:**
- Consumes: `FilterField` from Task 1.

- [ ] **Step 1: Rewrite the Getting Started passage in both files**

Decisions the prose must carry, in this order:

1. Lead with the default-slot form. The opening example becomes:

   ```python
   class Person(BaseModel):
       name: str = FilterField(f.Required | f.Unicode | f.NotEmpty)
       age: int = FilterField(f.Required | f.Int | f.Min(0))


   Person.model_validate({"name": "Phoenix", "age": "42"})
   # Person(name='Phoenix', age=42)
   ```

   Drop the `from typing import Annotated` import from that example. The sentence "pydantic can't read a field's type from a `filters` chain" goes: say that the annotation tells pydantic and the type checker what to expect, and the chain runs first.
2. `FilterField` takes `pydantic.Field`'s options: `retries: int = FilterField(f.Int | f.Min(0), default=3, le=10)`.
3. mypy compares the chain's output type with the annotation: `id: int = FilterField(f.Unicode)` is an error.
4. A short subsection on what the check doesn't cover, as a three-item list:
   - a missing required field is caught at runtime only, because mypy treats `FilterField(...)` as a default;
   - a chain typed `Any` (`f.Required`, `f.FilterMapper`, `f.FilterRepeater`) gets no check, and the check trusts the declared type, so `f.Unicode` still passes `None` through;
   - a chain whose output pydantic coerces (`when: datetime = FilterField(f.Unicode | f.Strip)`), or one typed wider than its field, is reported although it works.
5. The `Annotated` form still works: `Annotated[datetime, FilterField(f.Unicode | f.Strip)]`. Say when to use it: for the third limit above, and to keep mypy's required-field check on a model built by keyword. State the order difference: in `Annotated`, position decides; in the default slot, a `BeforeValidator` in the annotation runs before the chain.
6. Thread safety. Keep the existing reasoning and ADR 005 link, converted to the default-slot form:
   - each `FilterField(...)` call owns one lock; "The lock belongs to the `FilterField`" becomes a statement about the call, and "reusing one `Annotated` alias" becomes "reusing one call's result, in an `Annotated` alias or assigned to several fields";
   - "two `FilterField` instances are built from the same chain" becomes "two `FilterField` calls are given the same chain";
   - the unsafe `Article` example and the macro example use the default slot (`title: str = FilterField(text_chain | f.MaxLength(50))`, `title: str = FilterField(lambda: Text | f.MaxLength(50))`).

Keep everything else in the passage.

- [ ] **Step 2: Build the docs**

Run: `cd /Users/phx/Dev/filters-pydantic && uv run make -C docs clean >/dev/null && uv run make -C docs html SPHINXOPTS=-W 2>&1 | tail -3`
Expected: `build succeeded`, no warnings. Then confirm the function is documented: `rg -c 'FilterField' docs/_build/html/api.html` prints a number above 0.

- [ ] **Step 3: Check the examples run**

Copy each `FilterField` example from the README into a throwaway file under the session scratchpad and run it with `uv run python`. Expected: the safe examples build and validate; `Person.model_validate({"name": "Phoenix", "age": "42"})` prints `name='Phoenix' age=42`.

- [ ] **Step 4: Spelling**

Run the `phx:nz-english` skill's scan over `README.rst` and `docs/index.rst`, and report what it found.

- [ ] **Step 5: Commit**

Run `git status` to catch any related unstaged or untracked files (e.g. lock files after dependency changes), then use the `creative-commits` skill.

---

### Task 4: Verify, remove the plan, open the PR

- [ ] **Step 1: Full verification**

Run: `cd /Users/phx/Dev/filters-pydantic && uv run tox -p 2>&1 | tail -6 && uv run mypy src test && uv run ruff check && uv run black --check .`
Expected: every tox environment passes; the rest clean.

- [ ] **Step 2: Delete this plan**

Run: `cd /Users/phx/Dev/filters-pydantic && git rm docs/superpowers/plans/2026-12-26-filterfield-default-slot.md`. Then run `git status` to catch any related unstaged or untracked files, and commit with the `creative-commits` skill.

- [ ] **Step 3: Open the PR into `develop`**

Body written to `phx:technical-writing`, covering: the new form, what stops working (`isinstance(x, FilterField)`, `.filter_chain`, `str(FilterField(...))`, `FilterField` as a type annotation, code expecting the validator object), the three limits, and the `pydantic>=2.2` floor. Don't write `Closes #59`: the beta release closes it. A surrogate reviewer reads the README, `docs/index.rst` and the PR body before the PR is opened.

## Intentional Decisions

*(Populated during review — reviewers must not re-raise these)*

- The work runs in the main checkout on a feature branch, not a linked worktree: the session's native worktree tool acts on a different repository.
- Whether the release notes call the class-to-function change breaking is left to the release, not this plan.
- No tox or CI run uses the lowest allowed pydantic. ADR 009 records that as a consequence.

## Self-Review Checklist

- [ ] Does the plan header include a `**Worktree:**` field naming the existing checkout and branch?
- [ ] Does every commit step remind the agent to run `git status` first?
- [ ] Does the plan include an Intentional Decisions section?
- [ ] Does the final task delete the plan file?
