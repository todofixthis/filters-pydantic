.. image:: https://github.com/todofixthis/filters-pydantic/actions/workflows/build.yml/badge.svg
   :target: https://github.com/todofixthis/filters-pydantic/actions/workflows/build.yml
.. image:: https://readthedocs.org/projects/phx-filters-pydantic/badge/?version=latest
   :target: http://phx-filters-pydantic.readthedocs.io/

Pydantic Filters
================

Pydantic Filters connects `pydantic <https://docs.pydantic.dev/>`_ and
`Filters <https://filters.readthedocs.io/>`_, a library that validates and
converts a value with a chain of filters, such as ``f.Unicode | f.Strip``.
You declare your data as a pydantic model and give each field a filter chain
to validate it::

   import filters as f
   from filters_pydantic import FilterField
   from pydantic import BaseModel


   class Person(BaseModel):
       id: int = FilterField(f.Required | f.Int | f.Min(1))
       name: str = FilterField(f.Required | f.Unicode | f.Strip)


   Person.model_validate({"id": "42", "name": " Phoenix "})
   # Person(id=42, name='Phoenix')

A value that a chain rejects raises pydantic's ``ValidationError``. If you
already use Filters, the model takes the place of a ``filters.FilterMapper``
and the ``filters.FilterRunner`` around it.

The package adds two names:

- ``filters_pydantic.FilterField`` runs a filter chain as the validation for
  one field of a pydantic model.
- ``filters_pydantic.PydanticModel`` is a filter that validates a value
  against a pydantic model from inside a chain. It is also registered as a
  Filters extension, ``filters.ext.PydanticModel``. If you use a type checker,
  import it as ``filters_pydantic.PydanticModel``.

Guide
-----
The guide is the
`Pydantic Models <https://filters.readthedocs.io/en/latest/pydantic.html>`_
page of the Filters documentation. It covers defaults, moving a
``FilterMapper`` spec to a model, the mypy check and its limits, and
``PydanticModel``. The
`API documentation <https://phx-filters-pydantic.readthedocs.io/en/latest/api.html>`_
lists every argument.

.. caution::

   **A filter instance that is used outside its** ``FilterField`` **call can
   accept an invalid value when several threads validate**

   Each ``FilterField`` call locks its own chain. The lock does not cover a
   filter instance that is also used outside that call. Joining a chain to
   other filters with ``|`` reuses the chain's instances. So
   ``FilterField(base | f.MaxLength(50))`` and
   ``FilterField(base | f.MaxLength(2000))`` share the instances of ``base``,
   and two threads can run them at the same time. A filter instance also held
   by a ``FilterMapper``, or also run by other code, is shared in the same
   way.

   To share a chain safely, define it with the ``@f.filter_macro`` decorator,
   which builds new instances each time a chain uses it. Otherwise, pass
   ``FilterField`` a callable that builds every filter each time it runs, as
   in ``FilterField(lambda: f.Unicode | f.Strip)``. A callable that uses an
   existing instance, such as ``lambda: base | f.MaxLength(50)``, is still
   unsafe. See
   `Share a Chain Between Fields <https://filters.readthedocs.io/en/latest/pydantic.html#share-a-chain-between-fields>`_.

Installation
------------
Pydantic Filters needs Filters v4. Install the package by name::

   pip install phx-filters-pydantic

This package is an extension for Filters, so you can also install it as an
extra to ``phx-filters``::

   pip install 'phx-filters[pydantic]>=4'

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
