.. image:: https://github.com/todofixthis/filters-pydantic/actions/workflows/build.yml/badge.svg
   :target: https://github.com/todofixthis/filters-pydantic/actions/workflows/build.yml
.. image:: https://readthedocs.org/projects/phx-filters-pydantic/badge/?version=latest
   :target: http://phx-filters-pydantic.readthedocs.io/

Pydantic Filters
================

Pydantic integration for Filters

Getting Started
---------------
Install alongside `pydantic <https://docs.pydantic.dev/>`_ and
`filters <https://filters.readthedocs.io/>`_::

   pip install phx-filters-pydantic

Wrap a ``filters`` chain in ``FilterField`` and assign it to a field, where
``pydantic.Field`` would go. The type hint tells pydantic and your type checker
what to expect. The chain runs first and does the actual validation::

   import filters as f
   from pydantic import BaseModel

   from filters_pydantic import FilterField


   class Person(BaseModel):
       name: str = FilterField(f.Required | f.Unicode | f.NotEmpty)
       age: int = FilterField(f.Required | f.Int | f.Min(0))


   Person.model_validate({"name": "Phoenix", "age": "42"})
   # Person(name='Phoenix', age=42)

A value the chain rejects raises the model's usual ``pydantic.ValidationError``,
with every filter error message for that field joined into one.

``FilterField`` passes every other keyword argument to ``pydantic.Field``, so a
field can have a default, a description, or a constraint on the chain's output::

   class Config(BaseModel):
       retries: int = FilterField(f.Int | f.Min(0), default=3, le=10)

pydantic uses a default as it is, without running the chain on it, unless the
field or the model sets ``validate_default``. Give the default by keyword:
unlike ``pydantic.Field``, ``FilterField`` takes no positional default.

In a pydantic dataclass, a field with no default can't follow a ``FilterField``
field, as with ``pydantic.Field``. List it first, pass ``kw_only=True`` to the
dataclass decorator, or use the ``Annotated`` form.

mypy compares the chain's output type with the field's type hint, and reports a
field whose chain can't produce that type::

   class Ticket(BaseModel):
       # error: Incompatible types in assignment (expression has type "str",
       # variable has type "int")
       number: int = FilterField(f.Unicode)

What the Type Check Doesn't Cover
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
The check has limits:

- **A missing required field.** mypy reads ``FilterField(...)`` as a default
  value, so it treats the field as optional and accepts ``Person()``. pydantic
  still rejects the missing value at runtime.
- **A chain typed** ``Any``. ``f.FilterMapper``, ``f.FilterRepeater`` and
  ``f.Required`` on its own are typed ``Any``, so mypy accepts them for any type
  hint.
- **A type the chain declares but doesn't keep.** mypy trusts the declared type.
  ``f.Unicode`` declares ``str`` and passes ``None`` through, so
  ``name: str = FilterField(f.Unicode)`` passes mypy, and pydantic rejects
  ``None`` at runtime. Start the chain with ``f.Required`` to reject ``None`` in
  the chain.
- **A chain whose output pydantic converts.** mypy reports
  ``when: datetime = FilterField(f.Unicode | f.Strip)``, although the field
  works: pydantic converts the chain's ``str`` to a ``datetime``. mypy also
  reports a chain typed wider than its field, such as a custom
  ``BaseFilter[object]`` on an ``int`` field. Use the ``Annotated`` form for
  both.
- **A misspelt option.** mypy doesn't check the keyword arguments that
  ``FilterField`` passes to ``pydantic.Field``. It accepts
  ``FilterField(f.Int, defualt=3)``, and the field is then required at runtime.

The ``Annotated`` Form
~~~~~~~~~~~~~~~~~~~~~~
``FilterField`` also works as ``Annotated`` metadata, where mypy doesn't compare
the chain with the type hint::

   from datetime import datetime
   from typing import Annotated


   class Event(BaseModel):
       when: Annotated[datetime, FilterField(f.Unicode | f.Strip)]

Use this form for a field that relies on pydantic's conversion, as ``when`` does.
Use it too for a model that your code builds by keyword, such as
``Event(when=...)``: mypy reports a missing field in this form.

In this form, put a default after the type hint, not in the call. mypy doesn't
see a ``default`` inside the metadata, so it would report the field as missing::

   class Profile(BaseModel):
       nickname: Annotated[str | None, FilterField(f.Unicode)] = None

The two forms order validators differently. In the ``Annotated`` form, position
decides: before-validators run from right to left, so a ``BeforeValidator`` listed
before ``FilterField`` runs after the chain. In the default form, a
``BeforeValidator`` in the type hint always runs before the chain. For a
``BeforeValidator`` that must run after the chain, use the ``Annotated`` form and
list it before ``FilterField``.

Thread Safety
~~~~~~~~~~~~~
A chain built inline, such as ``f.Required | f.Unicode | f.NotEmpty``, is shared across every
validation of that field. So each ``FilterField(...)`` call makes a lock, and
serialises concurrent access to its chain with it (see
`ADR 005 <https://github.com/todofixthis/filters-pydantic/blob/main/docs/adr/005-serialise-shared-filter-chains.md>`_).
Reusing one call's result is safe, whether in an ``Annotated`` alias or assigned
to several fields: every use shares that one lock. Fields that share a result
also share its default and its other ``pydantic.Field`` options.

The lock can't protect a filter that is also used outside its ``FilterField``
call. That happens when two ``FilterField`` calls are given the same chain, when
code outside pydantic runs the chain directly, or when a shared chain is combined
into two others with ``|`` (on either side), or nested in a ``FilterMapper`` or
``FilterRepeater``. Each of these reuses the shared chain's filters rather than
copying them::

   text_chain: f.FilterChain[str] = f.Unicode | f.Strip


   class Article(BaseModel):
       # Unsafe: both chains hold text_chain's own Unicode and Strip filters
       title: str = FilterField(text_chain | f.MaxLength(50))
       body: str = FilterField(text_chain | f.MaxLength(2000))

``text_chain`` needs its type hint. Without one, mypy reads two filter classes
joined by ``|`` and assigned to a variable as a union of two types, not a
chain, and rejects the variable wherever a chain is expected.

For the unsafe cases above, or for an expensive chain (I/O, a slow computation) under
concurrent load, pass a zero-argument callable that builds every filter each time
it runs. A filter class counts as one, as in ``FilterField(f.Unicode)``. Each
validation then gets its own independent chain and skips the lock entirely.

To share a base chain, make it a filter macro. A macro builds new filters each
time a chain uses it::

   @f.filter_macro
   def Text() -> f.FilterChain[str]:
       return f.Unicode | f.Strip


   class Article(BaseModel):
       title: str = FilterField(lambda: Text | f.MaxLength(50))
       body: str = FilterField(lambda: Text | f.MaxLength(2000))

Without the lambdas, ``FilterField(Text | f.MaxLength(50))`` is safe too: each
field owns the chain its ``|`` builds, and its lock covers it.

A callable that uses an existing filter or chain anywhere, such as
``lambda: text_chain | f.MaxLength(50)`` or ``lambda: f.Required | text_chain``,
is unsafe, because every call reuses that chain's filter instances.

Sharing a filter with a ``FilterMapper`` or ``FilterRepeater`` also mislabels its
errors, even on one thread. Once a ``FilterMapper`` holds a filter, that filter's
errors carry the mapper's key wherever else it runs, so a ``title`` field using a
chain that a ``FilterMapper`` also holds under ``name`` reports ``name: Non-empty
value expected.`` A ``FilterRepeater`` does the same once it has run, with the
last list index it processed, such as ``1:``. A callable that builds every filter
avoids this too (see
`todofixthis/filters#175 <https://github.com/todofixthis/filters/issues/175>`_).

Validating a Model Inside a Filter Chain
-----------------------------------------
Going the other direction, wrap a pydantic model in ``PydanticModel`` to validate a
value against it from *inside* a ``filters`` chain — e.g. nested inside a
``FilterMapper`` or ``FilterRepeater``::

   import filters as f
   from pydantic import BaseModel

   from filters_pydantic import PydanticModel


   class Address(BaseModel):
       postcode: str


   schema = f.FilterMapper({"address": PydanticModel(Address)})
   runner = f.FilterRunner(schema, {"address": {}})
   runner.is_valid()
   # False
   runner.get_errors()
   # {'address.postcode': [{'code': 'invalid', 'message': 'Field required'}]}

Unlike ``FilterField``, which joins every chain error into one message,
``PydanticModel`` reports each pydantic validation error individually, keyed by
its dotted field path.

``PydanticModel`` is also registered as a `filters extension
<https://filters.readthedocs.io/en/latest/extensions.html>`_, so it's reachable as
``f.ext.PydanticModel`` without importing this package directly::

   import filters as f


   schema = f.FilterMapper({"address": f.ext.PydanticModel(Address)})

``FilterField`` isn't a ``filters.base.BaseFilter``, so it stays a plain import.

See the `full documentation <https://phx-filters-pydantic.readthedocs.io/>`_ for
more.

Requirements
------------
Pydantic Filters is known to be compatible with the following Python versions:

- 3.14
- 3.13
- 3.12

.. note::

   I'm only one person, so to keep from getting overwhelmed, I'm only committing to
   supporting the 3 most recent versions of Python.

Maintainers
-----------
To install the distribution for local development, some additional setup is required:

#. `Install uv <https://docs.astral.sh/uv/getting-started/installation/>`_ (only needs
   to be done once).

#. Run the following command to install additional dependencies::

      uv sync --group=dev

#. Activate pre-commit hook::

      uv run autohooks activate --mode=pythonpath

Running Unit Tests and Type Checker
-----------------------------------
Run the tests for all supported versions of Python using
`tox <https://tox.readthedocs.io/>`_::

   uv run tox -p

.. note::

   The first time this runs, it will take awhile, as mypy needs to build up its cache.
   Subsequent runs should be much faster.

If you just want to run unit tests in the current virtualenv (using
`pytest <https://docs.pytest.org>`_)::

   uv run pytest

If you just want to run type checking in the current virtualenv (using
`mypy <https://mypy.readthedocs.io>`_)::

   uv run mypy src test

Documentation
-------------
To build the documentation locally:

#. Switch to the ``docs`` directory::

    cd docs

#. Build the documentation::

    uv run make html SPHINXOPTS=-W

Releases
--------
A release bumps the version on ``develop`` and merges ``develop`` into ``main`` through
a pull request, then is built, GPG-signed, tagged, and published to `PyPI
<https://pypi.org/project/phx-filters-pydantic/>`_ and the `GitHub Releases page
<https://github.com/todofixthis/filters-pydantic/releases>`_. See
``.agents/skills/release/SKILL.md`` for the full, current procedure — that file is
the source of truth; this section only summarises it.
