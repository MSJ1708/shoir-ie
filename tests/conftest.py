"""Undo what a test page replaces.

A page that AppTest runs from a function has no monkeypatch, so some pages replace a function of a module directly. Left
in place, it changes every later test in the same process, for example a page without its upload box.
"""
import importlib
import importlib.util
from contextlib import contextmanager

import pytest

_REPLACED_BY_PAGES = ("streamlit", "shoir_enterprise_ops", "shoir_value_evidence")


@contextmanager
def functions_put_back():
    # The PostgreSQL jobs of CI install no app packages: without Streamlit there is no page that could replace anything.
    names = _REPLACED_BY_PAGES if importlib.util.find_spec("streamlit") else ()
    modules = [importlib.import_module(name) for name in names]
    before = [{key: value for key, value in vars(module).items() if callable(value)} for module in modules]
    try:
        yield
    finally:
        for module, functions in zip(modules, before):
            for key, value in functions.items():
                if getattr(module, key, None) is not value:
                    setattr(module, key, value)


@pytest.fixture(autouse=True)
def _functions_are_put_back():
    with functions_put_back():
        yield


@pytest.fixture
def put_back():
    return functions_put_back
