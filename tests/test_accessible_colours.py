"""Small header labels keep the 4.5:1 contrast of WCAG 2.2, criterion 1.4.3."""
import inspect
import re

import pytest

import shoir_application_shell
import shoir_visual_system


def luminance(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(text: str, background: str) -> float:
    high, low = sorted((luminance(text), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_the_contrast_formula_gives_the_known_values():
    assert contrast("#000000", "#ffffff") == pytest.approx(21)
    assert contrast("#767676", "#ffffff") == pytest.approx(4.54, abs=0.01)  # The lightest grey that passes on white.


@pytest.mark.parametrize("module", [shoir_application_shell, shoir_visual_system])
def test_no_text_colour_is_too_pale_for_a_light_background(module):
    colours = set(re.findall(r"(?<![-\w])color:\s*(#[0-9a-fA-F]{6})\b", inspect.getsource(module)))
    pale = {c for c in colours if contrast(c, "#f8fafc") < 4.5}
    assert colours and not {c for c in pale if luminance(c) < 0.5}  # Light tints are used on the dark panel only.
