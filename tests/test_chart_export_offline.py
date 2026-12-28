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


# ---- What each export button hands over when it is clicked -------------------------------------------------------------
# The page gives a download button a function; the browser runs it on a click. These tests record what the page gave each
# button and call it, so a button that makes the wrong file, or the right file the wrong way, fails here.

from test_customer_records import edge, open_module, sign_in  # noqa: E402,F401


@pytest.fixture
def buttons(monkeypatch):
    """Every download button a page draws, with the label and the ``data`` it was given (not yet called)."""
    import streamlit as st

    seen: list[dict] = []
    real = st.download_button

    def record(label, data=None, *args, **kwargs):
        seen.append({"label": str(label), "data": data, "kwargs": kwargs})
        return real(label, data, *args, **kwargs)

    monkeypatch.setattr(st, "download_button", record)
    return seen


def _the(buttons: list[dict], text: str) -> dict:
    found = [b for b in buttons if text in b["label"]]
    assert found, f"no button with {text!r}; the page drew {[b['label'] for b in buttons]}"
    return found[-1]


def _export_page():
    import pandas as pd
    import plotly.graph_objects as go

    import industrial_platform as p

    p.render_export_bar("Planning", [("Plan", pd.DataFrame({"a": [1, 2]}))], [("Chart", go.Figure(go.Bar(x=[1, 2], y=[3, 4]), layout={"title": "Plan"}))], "Enterprise", "synthetic-user")


def test_the_pdf_button_hands_over_a_pdf_with_the_chart_and_the_powerpoint_button_a_deck(buttons, drawn):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_function(_export_page, default_timeout=60).run()
    assert not app.exception and drawn == []  # drawing the page makes no picture
    pdf = _the(buttons, "Download PDF")["data"]()
    assert pdf[:5] == b"%PDF-" and [o.get("mathjax") for o in drawn] == [False]  # the chart is in the PDF
    deck = _the(buttons, "Download PowerPoint")["data"]()
    assert deck[:2] == b"PK" and b"ppt/slides/" in deck  # a zip of slides, not a PDF
    assert [o.get("mathjax") for o in drawn] == [False, False]  # one more picture, for the slide


def _studio(rows: int):
    from streamlit.testing.v1 import AppTest

    from test_prepared_exports_not_saved import _studio_page

    app = AppTest.from_function(_studio_page, args=(rows,), default_timeout=180).run()
    assert not app.exception
    return app


def test_the_live_chart_button_makes_an_offline_page_when_it_is_clicked(buttons, monkeypatch):
    import shoir_live_visuals as visuals

    made = []
    real = visuals.chart_html
    monkeypatch.setattr(visuals, "chart_html", lambda fig: made.append(1) or real(fig))
    app = _studio(2_000)
    assert made == []  # a page with plotly.js is not made while the page is drawn
    page = _the(buttons, "Download interactive chart (HTML)")["data"]()
    assert made == [1]
    html = bytes(page).decode("utf-8")
    assert _outside_scripts(html) == [] and len(html) > 1_000_000
    assert not app.exception


def test_the_chart_page_prepared_for_a_big_table_loads_nothing_from_outside(buttons):
    app = _studio(50_500)
    next(b for b in app.button if "Prepare interactive chart (HTML)" in str(b.label)).click()
    app.run()
    assert not app.exception
    page = _the(buttons, "Download interactive chart (HTML)")["data"]
    html = bytes(page).decode("utf-8")  # already made by the Prepare button, so it is bytes and not a function
    assert _outside_scripts(html) == [] and len(html) > 1_000_000


def _enterprise_page():
    import pandas as pd
    import streamlit as st

    import shoir_enterprise_layer as layer

    st.session_state["model_registry_df"] = pd.DataFrame(
        {"Model": ["A", "B", "C", "D"], "Accuracy": [0.81, 0.86, 0.79, 0.9], "Latency_ms": [120.0, 95.0, 140.0, 88.0]}
    )
    layer._render_enterprise_visual_evidence("Engineering Model Registry", "synthetic-user")


def test_the_enterprise_figure_button_draws_its_picture_when_it_is_clicked(buttons, drawn, monkeypatch):
    from streamlit.testing.v1 import AppTest

    import shoir_enterprise_layer as layer

    monkeypatch.setattr(layer, "record_artifact", lambda *a, **k: None)  # the page records provenance; not what is tested
    app = AppTest.from_function(_enterprise_page, default_timeout=90).run()
    assert not app.exception
    assert drawn == []  # drawing the page makes no picture
    png = _the(buttons, "Download exact figure")["data"]()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and [o.get("mathjax") for o in drawn] == [False]


def _results_page():
    import pandas as pd
    import streamlit as st

    from shoir_module_parity import _store_copy, parity_keys, render_universal_module_parity

    module = "Industrial Sustainability & LCA"
    if "seeded_for_the_test" not in st.session_state:
        _store_copy(parity_keys(module), pd.DataFrame({"Demand": [1.0, 2.0, 3.0, 4.0], "Line": list("ABCD")}), "mine.csv")
        st.session_state["seeded_for_the_test"] = True
    render_universal_module_parity(module, phase="results")


def test_the_evidence_bundle_of_a_module_is_made_when_its_button_is_clicked(buttons, monkeypatch):
    from streamlit.testing.v1 import AppTest

    import shoir_module_parity as parity

    made = []
    real = parity._build_export_zip
    monkeypatch.setattr(parity, "_build_export_zip", lambda *a, **k: made.append(1) or real(*a, **k))
    app = AppTest.from_function(_results_page, default_timeout=90).run()
    app.run()  # a second drawing of the page, as after any click
    assert not app.exception
    assert made == []  # the bundle holds a chart page with plotly.js; it is not made at each drawing
    bundle = _the(buttons, "Download evidence bundle")["data"]()
    assert made == [1]
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        pages = [n for n in z.namelist() if n.endswith("_live_chart.html")]
        assert len(pages) == 1 and _outside_scripts(z.read(pages[0]).decode("utf-8")) == []


def test_the_copilot_package_is_made_when_its_button_is_clicked_and_holds_the_run_on_the_page(edge, buttons, monkeypatch):  # noqa: F811
    import shoir_copilot_orchestrator as orchestrator

    made = []
    real = orchestrator.build_export_bundle
    monkeypatch.setattr(orchestrator, "build_export_bundle", lambda *a, **k: made.append(1) or real(*a, **k))
    app = open_module(sign_in("tenant-a"), "AI Copilot")
    app.session_state["model_registry_df"] = pd.DataFrame(
        {"Model": list("ABCDEFGH"), "Accuracy": [0.81, 0.86, 0.79, 0.9, 0.84, 0.88, 0.8, 0.92], "Latency_ms": [120.0, 95.0, 140.0, 88.0, 101.0, 90.0, 133.0, 80.0]}
    )
    app.selectbox(key="copilot_orchestrator_target").select("Engineering Model Registry").run()
    app.text_area(key="copilot_orchestrator_goal").input("Show the correlation between accuracy and latency").run()
    app.checkbox(key="copilot_orchestrator_approval").check().run()
    app.button(key="copilot_orchestrator_run_button").click().run()
    app.run()  # a second drawing of the page
    assert not app.exception
    assert made == []  # the package is not made when the workflow finishes or when the page is drawn again
    assert "copilot_orchestrator_export" not in app.session_state
    run = app.session_state["copilot_orchestrator_run"]
    package = _the(buttons, "Copilot Engineering Evidence Package")["data"]()
    assert made == [1]
    with zipfile.ZipFile(io.BytesIO(package)) as z:
        assert z.read("run_id.txt").decode() == run["run_id"]
        assert pd.read_csv(io.BytesIO(z.read("results.csv"))).shape == run["result"].shape
        assert "chart.html" in z.namelist()  # this request has a chart, so the page's graph is in the package
        assert _outside_scripts(z.read("chart.html").decode("utf-8")) == []
