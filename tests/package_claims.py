"""Find the sentences of a package that state a figure, a benefit, a result, an approval or a person.

The pilot package and the Arabic review package are templates. Nothing in them has been measured, approved or reviewed, so a
sentence that says otherwise is an invented claim. A list of known bad patterns only finds the claims someone thought of.
This module works the other way round: it finds the sentences that match a *kind* of claim (a figure, a benefit, a result, an
approval, a title and a name), and a package test compares that list with an allowed list in the test, where a change can be seen
in a review.

A scan by kind does not find every wording. "Fifty companies are waiting", "The price is five thousand a month", "The package was
sent to Fatima Al-Harbi" and "The interface is available in Arabic" all pass it (an independent review planted them, 2026-12-27).
So the sentences themselves are also pinned: ``sentences(text)`` of each package is compared with a file in
``tests/package_sentences/``, and any new or changed sentence fails until a person adds it there (``unpinned``).

What neither check shows: that a sentence is true. The pins were made on 2026-12-27 from the text as it stood, by the session that
wrote this change. The owner has not read them.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

PINS = Path(__file__).resolve().parent / "package_sentences"

_DIGITS = r"\d+(?:[.,]\d+)*"
_WORD_NUMBERS = (r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|sixty|ninety|"
                 r"hundred|thousand|half|third|quarter|fifth|tenth|double|twice|triple|thrice|dozen")
_UNITS = (r"(?:%|per[\s-]?cent|percent|usd|sar|eur|gbp|dollars?|riyals?|euros?|pounds?|minutes?|mins?|hours?|hrs?|days?|weeks?|"
          r"months?|years?|seconds?|x|times|fold)")

_POINTER = re.compile(
    r"\d{4}-\d{2}-\d{2}"                                                        # a date
    r"|\b[A-Za-z][A-Za-z0-9]*-\d[\w.-]*|\bFU\s\d+"                                 # D-13, V11A-7.4, FU-29, FU 28, R2-16
    r"|\b[A-Z]\d+[A-Za-z]*-[\w.-]+"                                              # V7-128, V11A-8.7
    r"|[\w./-]+\.(?:py|md|csv|ts|sql|ya?ml|json)\b"                               # a file name, which may hold a number
    r"|\b(?:sections?|items?|stages?|features?|annex|steps?|rows?|lines?|version)\s+\d+(?:\.\d+)*"
    r"(?:(?:\s*,\s*|\s+and\s+|\s+to\s+|\s+or\s+)\d+(?:\.\d+)*)*",             # section 4, stages 4, 6 and 9, Annex 7.4
    re.I)


def numbers(sentence: str) -> list[str]:
    """Numbers in ``sentence`` once dates, identifiers, file names and pointers to a section or an item are taken away."""
    return re.findall(r"\d+(?:[.,]\d+)*", _POINTER.sub(" ", sentence))


def _finds(pattern: str, flags: int = 0) -> Callable[[str], bool]:
    compiled = re.compile(pattern, flags)
    return lambda sentence: compiled.search(sentence) is not None


# Each kind is a way a sentence can state something that nobody has measured, decided or approved.
KINDS: dict[str, Callable[[str], bool]] = {
    "price or percentage": _finds(
        rf"(?:[$€£]|\b(?:USD|SAR|EUR|GBP)\b)\s?{_DIGITS}|{_DIGITS}\s?(?:%|per[\s-]?cent|percent|USD|SAR|EUR|GBP)", re.I),
    "quantity of time or money": _finds(rf"\b{_DIGITS}[\s-]?{_UNITS}(?!\w)|\b(?:{_WORD_NUMBERS})[\s-]+{_UNITS}(?!\w)", re.I),
    "multiplier": _finds(
        r"\b(?:twice|thrice|halve[sd]?|doubl(?:e|es|ed)|tripl(?:e|es|ed)|half the)\b|\b\d+(?:\.\d+)?\s?x\b"
        r"|\b(?:a|one)\s+(?:half|third|quarter|fifth|tenth)\b", re.I),
    "benefit": _finds(
        r"\b(?:saves?|saved|saving|savings|reduc(?:e|es|ed|tion|tions)|faster|quicker|shorter|cheaper|improv(?:e|es|ed|ement|ements)|"
        r"increas(?:e|es|ed)|payback|roi|return on investment|productivity|efficien(?:t|cy)|gains?|cuts?|fell|falls?|dropped|drops?|rose|"
        r"grew|boost(?:ed|s)?|lifted|shrank|trimmed|slashed)\b", re.I),
    "comparison": _finds(r"\b(?:less|fewer|lower|higher|more|better)\s+(?:time|effort|cost|costs|errors?|rework|downtime|waste)\b", re.I),
    "approval or result": _finds(
        r"\b(?:approved?|approves?|approval|reviewed|signed|certif\w+|verified|validated|confirm(?:s|ed)?|endorse[sd]?|accepted|"
        r"passed|achieved|delivered|completed|agreed|proved?|proven|succeeded|successful(?:ly)?)\b", re.I),
    "work done": _finds(
        r"\b(?:checked|tested|rendered|added|built|implemented|translated|finished|shipped|released|launched|deployed|restored|"
        r"measured|walked through|tried|installed|migrated|fixed|resolved|closed)\b", re.I),
    "capability claim": _finds(
        r"\b(?:supported|supports|ready|compliant|guaranteed?|fully|first-class|production-grade|enterprise-grade|available now)\b", re.I),
    "reported outcome": _finds(
        r"\b(?:reported|said|found|rated|scored|satisfied|delighted|liked|loved|preferred|recommend\w*|testimonials?|quoted?)\b", re.I),
    "number": lambda sentence: bool(numbers(sentence)),
    "person": _finds(
        r"\b(?:Dr|Prof|Professor|Mr|Mrs|Ms|Eng|Engineer|Sheikh|Sheikha)\.?\s+[A-Z][A-Za-z'-]+"
        r"|(?i:\b(?:reviewer|sponsor|lawyer|engineer|translator|partner|customer)\b)\s*(?:is|was|:|-|–|—|,)?\s*(?-i:[A-Z][a-z]+\s+[A-Z][A-Za-z'-]+)"),
}


# A full stop ends a sentence unless it follows a title or an abbreviation: "Dr. Hassan" is one name, not two sentences.
_SENTENCE_END = re.compile(r"(?<!\bDr\.)(?<!\bProf\.)(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMs\.)(?<!\bEng\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<=[.!?;])\s+(?=[A-Z\"(])")


def sentences(text: str) -> list[str]:
    """The units of a Markdown file: a heading, a list item, a table cell or a sentence of a paragraph.

    Code blocks are dropped. Markdown emphasis and backticks are removed so that ``**No-Go**`` and ``No-Go`` read the same.
    """
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    units: list[str] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            joined = re.sub(r"[*`]", "", " ".join(paragraph))
            units.extend(_SENTENCE_END.split(joined))
            paragraph.clear()

    for raw in text.splitlines():
        # A list number or a heading number is a marker, not a sentence: "2. Screens" must not split into "2." and "Screens".
        line = re.sub(r"^((?:#+\s*)?)(?:[-*]|\d+\.)\s+", r"\1", raw.strip())
        if not line:
            flush()
        elif line.startswith("|"):
            flush()
            if not re.fullmatch(r"\|[\s:|-]+\|?", line):
                for cell in line.strip("|").split("|"):
                    units.extend(_SENTENCE_END.split(re.sub(r"[*`]", "", cell)))
        elif line.startswith("#") or re.match(r"(?:[-*]|\d+\.)\s", raw.strip()):
            flush()
            paragraph.append(line)
            if line.startswith("#"):
                flush()
        else:
            paragraph.append(line)
    flush()
    cleaned = (re.sub(r"^(?:[-*]|\d+\.)\s+", "", re.sub(r"\s+", " ", re.sub(r"[*`]", "", unit)).strip()) for unit in units)
    unmarked = (re.sub(r"^#+\s*", "", unit) for unit in cleaned)
    return [unit for unit in unmarked if unit and unit != "—" and not unit.isdigit()]


def claim_sentences(text: str) -> list[tuple[str, tuple[str, ...]]]:
    """Each sentence that matches at least one kind, with the kinds it matches, in file order."""
    found = []
    for sentence in sentences(text):
        kinds = tuple(kind for kind, test in KINDS.items() if test(sentence))
        if kinds:
            found.append((sentence, kinds))
    return found


def unreviewed(text: str, allowed: list[str] | set[str]) -> list[str]:
    """Claim-bearing sentences of ``text`` that are not in ``allowed``."""
    allowed = set(allowed)
    return [sentence for sentence, _ in claim_sentences(text) if sentence not in allowed]


def pinned(name: str) -> list[str]:
    """The sentences pinned for package ``name`` (a file of ``tests/package_sentences/``): one per line, ``# `` lines are comments."""
    lines = (PINS / name).read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line.strip() and not line.startswith("# ")]


def unpinned(text: str, pins: list[str]) -> tuple[list[str], list[str]]:
    """(sentences of ``text`` that are not pinned, pinned sentences that are no longer in ``text``), each sorted. Order is not compared."""
    # sentences() leaves fenced code out; a claim in a code block must not escape, so each of its lines is pinned as "[code] ...".
    code = [f"[code] {line.strip()}" for block in re.findall(r"```.*?```", text, flags=re.S)
            for line in block.splitlines()[1:-1] if line.strip()]
    have, pin = Counter(sentences(text) + code), Counter(pins)
    return sorted((have - pin).elements()), sorted((pin - have).elements())


def stale(text: str, allowed: list[str] | set[str]) -> list[str]:
    """Sentences in ``allowed`` that are no longer in ``text``, so that the allowed list cannot drift from the package."""
    present = {sentence for sentence, _ in claim_sentences(text)}
    return sorted(set(allowed) - present)
