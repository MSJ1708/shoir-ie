"""No text from outside may keep the app busy. One process serves every customer, and a search pattern holds all of them up while it runs.

Each search pattern in the code is tried with long texts made of the characters that it knows. A pattern whose time grows
with the square of the length needs half a second or more for these texts, a sound one a few milliseconds.
"""
from __future__ import annotations

import ast
import re
import signal
import time
from pathlib import Path

import pandas as pd
import pytest

import re._parser as parser

ROOT = Path(__file__).parents[1]
CALLS = {"compile", "sub", "subn", "search", "match", "fullmatch", "findall", "finditer", "split", "contains", "replace", "extract", "extractall", "count"}
LENGTH = 10_000
# Start of the pattern: why it gets short texts only. A new line needs a limit at the place where the pattern is used.
SHORT_TEXTS = {
    r"(\w{3,})ement$": "words up to 40 letters", r"(\w{4,})ment$": "words up to 40 letters", r"(\w{2,}(?:[aeiouc]": "words up to 40 letters",
    r"[\s,]*([\w-]+)\s*=\s*": "used with match at one place of the text",
    r"([\w$.-]+)\s*=\s*('": "settings up to 4,000 characters", r"([^=;]+)=(": "settings up to 4,000 characters",
    r"[\(\[]([^\)\]]+)[\)\]]": "names cut at 500 characters", r"rel\s*=\s*[": "header cut at 8,000 characters",
    r"(?:\(([^)]+)\)|\[([^\]]+)\]|_([a-zA-Z%]+))$": "names cut at 200 characters", r"(?:^|[ _])(?:unit|units)\s*[:=]": "names cut at 200 characters",
}


def patterns():
    found = {}
    for path in sorted([*ROOT.glob("*.py"), *(ROOT / "pages").glob("*.py")]):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in CALLS and node.args):
                continue
            place, first = node.func.value, node.args[0]
            own = isinstance(place, ast.Name) and place.id == "re"
            column = isinstance(place, ast.Attribute) and place.attr == "str" and not any(k.arg == "regex" and getattr(k.value, "value", True) is False for k in node.keywords)
            if (own or column) and isinstance(first, ast.Constant) and isinstance(first.value, str):
                flags = 0
                for name in re.findall(r"\bre\.([A-Z]+)\b", ast.unparse(node)):
                    flags |= getattr(re, name)
                found.setdefault((first.value, "match" if node.func.attr == "match" else "fullmatch" if node.func.attr == "fullmatch" else "finditer", int(flags)), f"{path.name}:{node.lineno}")
    return [(*key, place) for key, place in found.items()]


def pieces(pattern):
    """The characters that a pattern knows, and one text that goes along with it."""
    known, along = set(), []
    kinds = {"CATEGORY_SPACE": " ", "CATEGORY_DIGIT": "1", "CATEGORY_WORD": "a"}

    def walk(tokens):
        for kind, value in tokens:
            kind = str(kind)
            if kind in ("LITERAL", "NOT_LITERAL"):
                known.add(chr(value))
                along.append(chr(value) if kind == "LITERAL" else "x")
            elif kind == "ANY":
                along.append("x")
            elif kind == "IN":
                ones = [chr(v) if str(k) == "LITERAL" else chr(v[0]) if str(k) == "RANGE" else kinds.get(str(v), "x") for k, v in value if str(k) != "NEGATE"]
                known.update(ones)
                along.append("x" if str(value[0][0]) == "NEGATE" else ones[0])
            elif kind in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
                walk(value[2])
            elif kind == "SUBPATTERN":
                walk(value[-1])
            elif kind == "BRANCH":
                before = len(along)
                for branch in value[1]:
                    del along[before:]
                    walk(branch)
            elif kind in ("ASSERT", "ASSERT_NOT"):
                before = len(along)
                walk(value[1])
                del along[before:]

    walk(parser.parse(pattern))
    return known, "".join(along)


class TooSlow(BaseException):
    pass


def seconds(run):
    """The time that the processor worked, cut off after two seconds."""
    def stop(*_):
        raise TooSlow

    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, 2)
    start = time.thread_time()
    try:
        run()
    except TooSlow:
        return max(2.0, time.thread_time() - start)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)
    return time.thread_time() - start


def slowest(pattern, how, flags):
    known, along = pieces(pattern)
    compiled, worst = re.compile(pattern, flags), (0.0, "")
    signs = sorted(known & set(" ([{'\"_=.,-@/\\"))
    units = sorted({*signs, " ", "a", "1", "(", ".", *(one + two for one in signs[:6] for two in signs[:6] if one != two), *(sign + "a" for sign in signs), along[1:3], along[2:4]} - {""})
    for front in sorted({along[:n] for n in (0, 1, 2, 4)}):
        for unit in units:
            for end in ("\x01", "@"):
                text = front + (unit * LENGTH)[:LENGTH] + end
                taken = seconds(lambda text=text: [None for _ in compiled.finditer(text)] if how == "finditer" else getattr(compiled, how)(text))
                worst = max(worst, (taken, f"{front!r} then {unit!r}"))
                if taken > 0.25:
                    return worst
    return worst


def test_no_search_pattern_gets_slow_with_a_long_text():
    everything, bad = patterns(), []
    assert len(everything) > 150
    for pattern, how, flags, place in everything:
        if any(pattern.startswith(start) for start in SHORT_TEXTS):
            continue
        taken, text = slowest(pattern, how, flags)
        if taken > 0.25:
            bad.append(f"{place}: {taken:.2f} s for {text}: {pattern[:80]}")
    assert bad == []


@pytest.mark.parametrize("pattern", [r"[(\[]\s*([^()\[\]]+?)\s*[)\]]\s*$", r"^[^@\s]+@[^@\s]+\.[^@\s]+$", r'"(?:[^"\\]|\\.)*"'])
def test_the_check_finds_the_patterns_that_were_slow(pattern):
    assert slowest(pattern, "finditer", 0)[0] > 0.25


def hostile_uses():
    import shoir_adoption_engine
    import shoir_app_calculations
    import shoir_data_dictionary
    import shoir_enterprise_layer
    import shoir_enterprise_ops
    import shoir_excel_foundation
    import shoir_excel_studio
    import shoir_industrial_workbook
    import shoir_search
    import shoir_shadowshift
    import shoir_tool_trust_center

    one = pd.Series([1, 2])
    return {
        "column name": (shoir_data_dictionary.match_column, "(", " "),
        "field": (lambda text: shoir_excel_foundation.classify_field(text, one), "(", "("),
        "unit": (lambda text: shoir_enterprise_ops.infer_data_intelligence(pd.DataFrame({text: one})), "", " "),
        "profile": (lambda text: shoir_enterprise_layer.profile_data_intelligence(pd.DataFrame({text: one})), "unit:", " "),
        "address": (shoir_enterprise_layer._kept_address, "a=", "_"),
        "formula": (lambda text: shoir_excel_studio._excel_formula_dependencies([{"Formula": text, "Sheet": "S"}]), "=", "a"),
        "formula of a workbook": (lambda text: shoir_adoption_engine.extract_formula_dependencies(text, "S"), "=", "a"),
        "edit": (lambda text: shoir_industrial_workbook._copilot_edit(text[:900], {"S": pd.DataFrame({"a": one})}, "S"), "rename ", " "),
        "search": (shoir_search._stem, "", "ti"),
        "literature": (shoir_app_calculations.parse_bibtex, "@a{b, a", "-"),
        "time": (shoir_shadowshift._time_stamp, "1.", "1-"),
        "support text": (shoir_tool_trust_center.redact_diagnostic_text, "a@", "a."),
    }


@pytest.mark.parametrize("use", ["column name", "field", "unit", "profile", "address", "formula", "formula of a workbook", "edit", "search", "literature", "time", "support text"])
def test_long_texts_from_outside_do_not_hold_up_the_app(use):
    run, front, unit = hostile_uses()[use]

    def call():
        try:
            run(front + unit * (30_000 // len(unit)) + "\x01")
        except ValueError:
            pass  # A refusal is fine.

    seconds(call)  # The first call also loads modules.
    assert seconds(call) < 0.5


def test_the_new_forms_read_the_same_as_before():
    from shoir_adoption_engine import extract_formula_dependencies
    from shoir_data_dictionary import _written_unit
    from shoir_excel_studio import _excel_formula_dependencies

    old = re.compile(r"[(\[]\s*([^()\[\]]+?)\s*[)\]]\s*$")
    for name in ("Weight (kg)", "Weight [ kg ] ", "a (b) c", "a (b) (c)", "((kg))", "(kg", "kg)", "x (kg]", "Speed (m/s) ", "[a](b)", "()", ""):
        found = old.search(name)
        assert _written_unit(name) == ((name[:found.start()], found.group(1)) if found else (name, ""))
    assert len(extract_formula_dependencies("='My Sheet'!A1+Data_2!$B$3+C4", "S")) == 3
    assert len(_excel_formula_dependencies([{"Formula": "='My Sheet'!A1+Data_2!$B$3+C4", "Sheet": "S"}])) == 3


def test_an_email_address_has_a_length():
    source = next(node for node in ast.walk(ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))) if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "_EMAIL_RE")
    pattern = re.compile(source.value.args[0].value)
    assert pattern.match("name@company.com") and pattern.match("a" * 240 + "@company.com")
    assert not pattern.match("a" * 250 + "@company.com") and not pattern.match("name@company")
    assert seconds(lambda: pattern.match("a@" + "." * 300_000 + "@")) < 0.1
