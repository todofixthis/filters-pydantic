Pydantic Filters
================

.. toctree::
   :maxdepth: 1
   :caption: Contents:

   api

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
``PydanticModel``. The :doc:`API documentation <api>` lists every argument.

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

I'm only one person, so to keep from getting overwhelmed, I'm only committing to
supporting the 3 most recent versions of Python.
