"""Undo what a test page replaces.

A page that AppTest runs from a function has no monkeypatch, so some pages replace a function of a module directly. Left
in place, it changes every later test in the same process, for example a page without its upload box.
"""
import importlib

import pytest

_REPLACED_BY_PAGES = ("streamlit", "shoir_enterprise_ops", "shoir_value_evidence")


@pytest.fixture(autouse=True)
def _functions_are_put_back():
    modules = [importlib.import_module(name) for name in _REPLACED_BY_PAGES]
    before = [{key: value for key, value in vars(module).items() if callable(value)} for module in modules]
    yield
    for module, functions in zip(modules, before):
        for key, value in functions.items():
            if getattr(module, key, None) is not value:
                setattr(module, key, value)
