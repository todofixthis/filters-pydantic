## Architecture

A thin integration layer between [pydantic](https://docs.pydantic.dev/) and phx-filters, in `src/filters_pydantic/`, working in both directions:

- `FilterField` runs a filter chain as a pydantic field's validation. It is a function returning a `FieldInfo` that carries the chain's validator, used in a field's default slot (`name: str = FilterField(chain)`) or as `typing.Annotated` metadata. Build that `FieldInfo` with `FieldInfo.from_annotation`; never mutate or subclass a `FieldInfo`, and keep `default` on a type variable of its own (ADR 009).
- `PydanticModel` runs a pydantic model as a filter in a chain, registered as a `filters.extensions` entry point so it is also `filters.ext.PydanticModel` (ADR 006). `FilterField` is not a filter, so it stays a plain import.

The `phx-filters` skill covers the non-obvious parts of wiring the two together.

Every module declares `__all__` and imports explicitly, never with a wildcard. To add a public symbol:

- export it from `src/filters_pydantic/__init__.py` and add it to `__all__`;
- if it subclasses `BaseFilter`, register it as a `filters.extensions` entry point in `pyproject.toml`, named after the class, and assert that it resolves in `test/test_entry_points.py`;
- document it in todofixthis/filters' `docs/pydantic.rst`, name it in the blurbs for this package in that repo's `README.rst`, `docs/index.rst` and `docs/extension_filters.rst`, and name it in the summary that this repo's `README.rst` and `docs/index.rst` both carry.

The user guide is prose in todofixthis/filters' `docs/pydantic.rst`. Of the user guide, this repo's `README.rst` and `docs/index.rst` keep only the same summary, a link to the guide, and the thread-safety caution, which stays in both (ADR 005); their other sections are unaffected. Keep the caution's contents too: its `|` example and its two fixes. ADRs 005 and 009 describe more guide text in the README (the callable form for an expensive chain, safe reuse of one call's result, errors filed under a `FilterMapper`'s key, the type check's limits): the guide carries that text, so don't restore it to the README. A changed symbol needs the guide updated wherever the change shows there. Where this session doesn't have filters checked out, list the docs change under a "Docs for todofixthis/filters" heading in the PR description, and tell the person you're working with.

In the template-owned `pyproject.toml`, this project's own content is the entry point, `[project]`'s dependencies, keywords and classifiers, the RUF012 ignore, and `[tool.uv]`'s `exclude-newer-package`. Edit them here and keep them through a template-update conflict.

`exclude-newer-package` exempts the todofixthis packages this project depends on from uv's 3-day wait for good (ADR 030 in todofixthis/cookiecutter-py), so keep each exemption after its release is 3 days old, despite `AGENTS.md`. Add one for any todofixthis package this project starts depending on.

`.github/workflows/project.yml`'s `lowest-pydantic` job runs the suite on the pydantic floor. Where the job fails, make the change work on the floor: raising the floor is the maintainer's call, and changes ADR 009. When the pydantic floor in `pyproject.toml` moves, move the job's `LOWEST_PYDANTIC_VERSION` with it. When the oldest supported Python moves, move the job's `LOWEST_PYTHON_VERSION`, unless the pydantic floor has no wheels for that Python: pydantic 2.2 has none from Python 3.13 (2.8 is the first with them), so dropping Python 3.12 means raising the floor too, and you stop and ask the maintainer.

A forward-reference annotation uses `typing.Optional` or `typing.Union`, never `X | None`: `"ClassName" | None` raises `TypeError` at runtime (`str.__or__`), which Sphinx can't recover from. Put `# Use Optional for Sphinx compat` on the line before the annotation; for a return type, on the line before `) ->`, splitting a one-line signature to make one.

## Tests

One module per public symbol, `test/test_<symbol>.py`, each with a module docstring and functions named `test_<symbol>_<scenario>`; `test/test_entry_points.py` checks the entry points. Build chains with `import filters as f`, and import this package's symbols from `filters_pydantic` directly.

The existing tests' multi-line docstrings predate `.agents/rules/testing.md`'s one-line rule; write new ones to it.

## Package

The PyPI name is `phx-filters-pydantic`; the import name is `filters_pydantic`.
