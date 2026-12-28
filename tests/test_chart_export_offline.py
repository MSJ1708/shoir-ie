"""R2-37: a chart picture or an exported chart page asks no outside host for a script, and a picture is made when asked for."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import pytest

import shoir_chart_image as chart_image

ROOT = Path(__file__).resolve().parents[1]


def _figure() -> go.Figure:
    return go.Figure(go.Bar(x=["a", "b"], y=[1, 2]), layout={"title": "Output by line"})


def _outside_scripts(html: str) -> list[str]:
    return re.findall(r'<script[^>]*\bsrc="(https?://[^"]+)"', html)


def test_a_picture_is_drawn_with_mathjax_switched_off(monkeypatch):
    import kaleido
    from kaleido._page_generator import PageGenerator

    seen = {}

    def fake(fig, path=None, opts=None, *, topojson=None, kopts=None):
        seen["kopts"], seen["opts"] = dict(kopts or {}), dict(opts or {})
        return b"\x89PNG-fake"

    monkeypatch.setattr(kaleido, "calc_fig_sync", fake)
    assert chart_image.chart_png(_figure(), width=800, height=450, scale=2) == b"\x89PNG-fake"
    assert seen["kopts"]["mathjax"] is False
    assert seen["opts"] == {"format": "png", "width": 800, "height": 450, "scale": 2}
    # The page that kaleido builds for those options names no outside host; the default page does (the control).
    assert "cdnjs.cloudflare.com" not in PageGenerator(mathjax=seen["kopts"]["mathjax"]).generate_index()
    assert "cdnjs.cloudflare.com" in PageGenerator().generate_index()


def test_a_real_picture_is_a_png():
    png = chart_image.chart_png(_figure(), width=600, height=340, scale=1)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) > 2000


def test_a_figure_that_is_not_a_plotly_figure_is_drawn_by_its_own_method():
    class Other:
        def to_image(self, **kwargs):
            return b"other:" + repr(sorted(kwargs.items())).encode()

    out = chart_image.chart_png(Other(), width=10, height=20, scale=3)
    assert out.startswith(b"other:") and b"('width', 10)" in out and b"('scale', 3)" in out


def test_a_chart_page_carries_plotly_js_and_loads_nothing_from_outside():
    page = chart_image.chart_html(_figure())
    assert _outside_scripts(page) == []
    assert len(page) > 1_000_000  # plotly.js itself is inside the file
    # The control: the setting the product used before loads a script from a CDN.
    assert _outside_scripts(_figure().to_html(full_html=True, include_plotlyjs="cdn")) != []


def test_the_copilot_package_chart_page_loads_nothing_from_outside():
    from shoir_upgrade import build_workbook_bundle

    frame = pd.DataFrame({"line": ["A", "B"], "units": [10, 12]})
    bundle = build_workbook_bundle("Package", [("Sheet", frame)], figures=[("Sheet", _figure())])
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        pages = [n for n in z.namelist() if n.endswith(".html")]
        assert pages and not any(_outside_scripts(z.read(n).decode("utf-8")) for n in pages)
        assert any(n.endswith(".png") and z.read(n)[:4] == b"\x89PNG" for n in z.namelist())


def _tiny_png() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (10, 120, 200)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def drawn(monkeypatch):
    """Every picture the product draws, as the options kaleido was given (no browser is started)."""
    import kaleido

    seen: list[dict] = []
    png = _tiny_png()

    def fake(fig, path=None, opts=None, *, topojson=None, kopts=None):
        seen.append(dict(kopts or {}))
        return png

    monkeypatch.setattr(kaleido, "calc_fig_sync", fake)
    return seen


def test_the_pdf_report_draws_its_charts_with_mathjax_off(drawn):
    import industrial_platform as platform

    pdf = platform.export_pdf("Report", [("Plan", pd.DataFrame({"a": [1, 2]}))], [("Chart", _figure())])
    assert pdf[:5] == b"%PDF-"
    assert [o.get("mathjax") for o in drawn] == [False]


def test_the_powerpoint_draws_its_charts_with_mathjax_off(drawn):
    import industrial_platform as platform

    deck = platform.export_pptx("Deck", [("Plan", pd.DataFrame({"a": [1, 2]}))], [("Chart", _figure())])
    assert deck[:2] == b"PK"
    assert [o.get("mathjax") for o in drawn] == [False]


def test_the_research_bundle_draws_its_figures_with_mathjax_off(drawn):
    from shoir_enterprise_layer import build_research_paper_bundle

    bundle = build_research_paper_bundle("Paper", "Planning", [("Plan", pd.DataFrame({"a": [1]}))], [("Chart", _figure()), ("Chart 2", _figure())])
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        assert sum(1 for n in z.namelist() if n.endswith(".png")) == 2
    assert [o.get("mathjax") for o in drawn] == [False, False]


def test_the_workbook_package_draws_its_charts_with_mathjax_off(drawn):
    from shoir_upgrade import build_workbook_bundle

    build_workbook_bundle("Package", [("Sheet", pd.DataFrame({"a": [1]}))], figures=[("Sheet", _figure())])
    assert [o.get("mathjax") for o in drawn] == [False]


def test_the_copilot_export_chart_page_loads_nothing_from_outside():
    from shoir_copilot_orchestrator import build_export_bundle

    bundle = build_export_bundle(
        "Compare the lines", "Planning", "run-1", {"rows": 2, "columns": 1}, {"name": "Summary"},
        pd.DataFrame({"line": ["A", "B"], "units": [10, 12]}), "Line B made more.", _figure(),
    )
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        page = z.read("chart.html").decode("utf-8")
    assert _outside_scripts(page) == [] and len(page) > 1_000_000


def test_the_module_export_chart_page_loads_nothing_from_outside():
    from shoir_module_parity import _build_export_zip

    bundle = _build_export_zip("Planning", pd.DataFrame({"a": [1]}), {}, {}, b"xlsx", _figure().to_json())
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        pages = [n for n in z.namelist() if n.endswith("_live_chart.html")]
        assert len(pages) == 1
        page = z.read(pages[0]).decode("utf-8")
    assert _outside_scripts(page) == [] and len(page) > 1_000_000


def test_the_export_bar_makes_no_picture_until_a_button_is_clicked(monkeypatch):
    """Drawing a page with a chart does no export work; the PDF and the PowerPoint are made on a click."""
    from streamlit.testing.v1 import AppTest

    import industrial_platform as platform

    calls = {"pdf": 0, "pptx": 0, "png": 0}
    monkeypatch.setattr(platform, "export_pdf", lambda *a, **k: calls.__setitem__("pdf", calls["pdf"] + 1) or b"%PDF-x")
    monkeypatch.setattr(platform, "export_pptx", lambda *a, **k: calls.__setitem__("pptx", calls["pptx"] + 1) or b"PK-x")
    monkeypatch.setattr(platform, "chart_png", lambda *a, **k: calls.__setitem__("png", calls["png"] + 1) or b"\x89PNG")

    def page():
        import pandas as pd
        import plotly.graph_objects as go
        import industrial_platform as p

        p.render_export_bar("Planning", [("Plan", pd.DataFrame({"a": [1, 2]}))], [("Chart", go.Figure(go.Bar(x=[1], y=[1])))], "Enterprise", "user")

    app = AppTest.from_function(page, default_timeout=60).run()
    assert not app.exception
    assert calls == {"pdf": 0, "pptx": 0, "png": 0}
    buttons = [str(getattr(el.proto, "label", "")) for el in app.get("download_button")]
    assert any("Download PDF" in label for label in buttons) and any("Download PowerPoint" in label for label in buttons)
