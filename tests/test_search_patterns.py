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
LENGTH = 15_000
# Start of the pattern: why it gets short texts only, and every place that uses it. A new use needs a limit there and an entry here.
SHORT_TEXTS = {
    r"(\w{3,})ement$": ("words up to 40 letters", ["shoir_search.py"]), r"(\w{4,})ment$": ("words up to 40 letters", ["shoir_search.py"]),
    r"(\w{2,}(?:[aeiouc]": ("words up to 40 letters", ["shoir_search.py"]),
    r"[\s,]*([\w-]+)\s*=\s*": ("used with match at one place of the text", ["shoir_app_calculations.py"]),
    r"([\w$.-]+)\s*=\s*('": ("settings up to 4,000 characters", ["shoir_enterprise_layer.py"]),
    r"([^=;]+)=(": ("settings up to 4,000 characters", ["shoir_enterprise_layer.py"]),
    r"[\(\[]([^\)\]]+)[\)\]]": ("names cut at 500 characters", ["shoir_excel_foundation.py"]),
    r"rel\s*=\s*[": ("header cut at 8,000 characters", ["shoir_enterprise_layer.py"]),
    r"(?:\(([^)]+)\)|\[([^\]]+)\]|_([a-zA-Z%]+))$": ("names cut at 200 characters", ["shoir_enterprise_services.py", "shoir_module_parity.py"]),
    r"(?:^|[ _])(?:unit|units)\s*[:=]": ("names cut at 200 characters", ["shoir_enterprise_layer.py"]),
}
# Calls whose pattern is put together while the app runs, or stands in a variable. Each was looked at by a person or tried by hand.
NOT_WRITTEN_OUT = [
    'shoir_160.py drop',
    "shoir_connector_guard.py ''.join(piece)",
    'shoir_enterprise_layer.py f"""\\\\brel\\\\s*=\\\\s*(?:\\\\"[^\\\\"]*\\\\b{word}\\\\b[^\\\\"]*\\\\"|\'?{wo',
    "shoir_enterprise_layer.py f'(?:\\\\[[0-9a-fA-F:.]{{2,45}}\\\\]|{_LABEL}(?:\\\\.{_LABEL})*\\\\.",
    "shoir_enterprise_layer.py f'(?:tcp:)?{_LABEL}(?:\\\\.{_LABEL})*(?:\\\\\\\\[\\\\w$]{{1,30}})?(?",
    "shoir_enterprise_layer.py f'jdbc:oracle:thin:@(?://)?{_HOST.pattern}(?:[:/][\\\\w.]{{1,4",
    'shoir_enterprise_layer.py pattern',
    'shoir_excel_studio.py pattern',
    'shoir_industrial_workbook.py pattern',
    'shoir_live_visuals.py _DATE_TEXT',
    'shoir_live_visuals.py pattern',
    'shoir_numbers.py pattern',
    "shoir_records.py f'\\\\[{_CELL}(?:, {_CELL}){{{len(columns) - 1}}}\\\\]'",
    # One alternative and one character class, no repeat: 0.9 ms for 15,000 characters of ";", tab and "=" tried by hand (limit 250 ms).
    "shoir_safe_export.py '(?:^|[;\\t])[' + re.escape(''.join(_FORMULA_STARTS)) + ']'",
    "shoir_shadowshift.py '(?<!\\\\d)' + _AFTER_A_YEAR + '(?=(\\\\d{1,2})[-/., ]+(\\\\d{1,2}",
]


def patterns(skipped=None):
    """Each pattern with all its places. The calls without a written-out pattern go into ``skipped``."""
    found = {}
    for path in sorted([*ROOT.glob("*.py"), *(ROOT / "pages").glob("*.py")]):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in CALLS and node.args):
                continue
            place, first = node.func.value, node.args[0]
            own = isinstance(place, ast.Name) and place.id == "re"
            column = isinstance(place, ast.Attribute) and place.attr == "str" and not any(k.arg == "regex" and getattr(k.value, "value", True) is False for k in node.keywords)
            if (own or column) and not (isinstance(first, ast.Constant) and isinstance(first.value, str)) and skipped is not None:
                skipped.append(f"{path.name} {ast.unparse(first)[:60]}")
            if (own or column) and isinstance(first, ast.Constant) and isinstance(first.value, str):
                flags = 0
                for name in re.findall(r"\bre\.([A-Z]+)\b", ast.unparse(node)):
                    flags |= getattr(re, name)
                how = node.func.attr if node.func.attr in ("match", "fullmatch") else "finditer"
                if node.func.attr == "compile":  # Used below with the name it is given.
                    how = how_used(path, node)
                found.setdefault((first.value, how, int(flags)), []).append(f"{path.name}:{node.lineno}")
    return [(*key, places) for key, places in found.items()]


def how_used(path, node):
    """Whether a compiled pattern is only used from the start of a text."""
    text = path.read_text(encoding="utf-8")
    line = text.splitlines()[node.lineno - 1]
    name = re.match(r"\s*(\w+) = re\.compile\(", line)
    if not name:
        return "finditer"
    uses = set(re.findall(rf"\b{name[1]}\.(\w+)\(", text))
    return uses.pop() if len(uses) == 1 and uses <= {"match", "fullmatch"} else "finditer"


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
                known.update(chr(v[1]) for k, v in value if str(k) == "RANGE")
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
    words = re.findall(r"[A-Za-z][\w-]+", re.sub(r"\\.|\(\?\w+", " ", pattern))
    return known, "".join(along), [word.lower() for word in words if len(word) < 12]


class TooSlow(BaseException):
    pass


def seconds(run):
    """The time that the processor worked, cut off after two seconds."""
    def stop(*_):
        raise TooSlow

    before = signal.signal(signal.SIGVTALRM, stop)
    signal.setitimer(signal.ITIMER_VIRTUAL, 2)
    start = time.thread_time()
    try:
        run()
    except TooSlow:
        return max(2.0, time.thread_time() - start)
    finally:
        signal.setitimer(signal.ITIMER_VIRTUAL, 0)
        signal.signal(signal.SIGVTALRM, before)
    return time.thread_time() - start


def slowest(pattern, how, flags):
    known, along, words = pieces(pattern)
    compiled, worst = re.compile(pattern, flags), (0.0, "")
    signs = sorted(known & set(" ([{'\"_=.,-@/\\"))
    units = {*known, " ", "a", "1", "(", ".", *words, *(one + two for one in signs[:6] for two in signs[:6] if one != two), *(sign + "a" for sign in signs), along[1:3], along[2:4]}
    units = sorted(units - {""})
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
    skipped, bad, exempt = [], [], {}
    everything = patterns(skipped)
    assert len(everything) > 150
    assert sorted(skipped) == sorted(NOT_WRITTEN_OUT)
    for pattern, how, flags, place in everything:
        start = next((start for start in SHORT_TEXTS if pattern.startswith(start)), None)
        if start:
            exempt.setdefault(start, []).extend(one.split(":")[0] for one in place)
            continue
        taken, text = slowest(pattern, how, flags)
        if taken > 0.25:
            bad.append(f"{place}: {taken:.2f} s for {text}: {pattern[:80]}")
    assert bad == []
    assert {start: sorted(places) for start, places in exempt.items()} == {start: places for start, (_, places) in SHORT_TEXTS.items()}


@pytest.mark.parametrize("pattern", [r"[(\[]\s*([^()\[\]]+?)\s*[)\]]\s*$", r"^[^@\s]+@[^@\s]+\.[^@\s]+$", r'"(?:[^"\\]|\\.)*"', "é+é+x", "[2-9]+[2-9]+z", r"!+[^?]*\?", "%.*%x", r"#[^\n]*#x$",
                                     r"\*\*(.+?)\*\*x", r"\bsk-(?=[\w-]*[0-9][\w-]*[0-9])[\w-]{16}"])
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


def test_the_text_of_a_filter_is_not_a_search_pattern():
    from shoir_industrial_workbook import apply_query_pipeline
    from shoir_upgrade import excel_textsplit

    table = pd.DataFrame({"a": ["a" * 24, "C++ (new)", "c++", "cc"]})

    def found(text):
        return apply_query_pipeline(table, [{"type": "filter", "column": "a", "op": "contains", "value": text}])["a"].tolist()

    assert found("C++") == ["C++ (new)", "c++"] and found("(") == ["C++ (new)"]
    assert seconds(lambda: found("(a|a)*?(?!b)c")) < 0.25
    assert excel_textsplit(pd.DataFrame({"a": ["1||2"]}), "a", "||").values.tolist() == [["1", "2"]]


def test_a_cell_does_not_hold_up_an_export():
    from shoir_data_export import _SECRET_TEXT
    from shoir_safe_export import safe_csv

    assert _SECRET_TEXT.search("key sk-abcd-12efgh-ijklmnop") and not _SECRET_TEXT.search("sk-abcdefghijklmnopqrstuv")
    assert seconds(lambda: _SECRET_TEXT.search("sk-" * 40_000)) < 0.5
    assert seconds(lambda: safe_csv(pd.DataFrame({"a": ["+" + "0" * 200_000 + "x"]}))) < 0.5
    assert safe_csv(pd.DataFrame({"a": ["+12.", "-.5e3", "+1x"]}), index=False).split() == ["a", "+12.", "-.5e3", "'+1x"]


def test_an_unclosed_literature_file_is_read_in_one_pass():
    from shoir_app_calculations import parse_bibtex

    assert seconds(lambda: parse_bibtex('@a{k,x="{ ' * 8_000)) < 1
    assert parse_bibtex('@a{k, title = {A {B} "c"}, year = "20{"}26"}')[0]["title"] == 'A B "c"'


def test_an_edit_keeps_the_spaces_of_a_name():
    from shoir_industrial_workbook import _copilot_edit

    assert list(_copilot_edit("drop a   b", {"S": pd.DataFrame({"a   b": [1], "c": [2]})}, "S")[0]["S"].columns) == ["c"]
    with pytest.raises(ValueError, match="long gap"):
        _copilot_edit("rename a" + " " * 40 + "to b", {"S": pd.DataFrame({"a": [1]})}, "S")
