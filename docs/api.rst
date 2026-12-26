API Documentation
=================

.. automodule:: filters_pydantic

..
   autodoc can't document a PEP 695 type parameter of a class or a function,
   which isn't a module attribute, yet the signatures of ``FilterField`` and
   ``PydanticModel`` reference theirs.

.. py:data:: FilterField.D
   :module: filters_pydantic

   Type parameter of :py:func:`FilterField`: the type of its ``default``.

.. py:data:: FilterField.T
   :module: filters_pydantic

   Type parameter of :py:func:`FilterField`: the filter chain's output type.

.. py:data:: PydanticModel.T_model
   :module: filters_pydantic

   Type parameter of :py:class:`PydanticModel`: the pydantic model it validates
   against, and so the type of the instance it returns.
