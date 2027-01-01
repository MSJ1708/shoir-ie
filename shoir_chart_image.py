"""Chart images and chart pages that make no request to an outside host.

Plotly draws a picture with a browser that kaleido starts. By default kaleido tells that browser to load MathJax from
cdnjs.cloudflare.com, so every picture made on the server asks an outside host for a script (register row R2-37). Nothing
in Shoir-IE draws a formula, so the request is switched off here. ``chart_html`` carries plotly.js inside the file instead of
a link to a CDN, so a customer who opens an exported chart loads nothing from outside either.

A picture is made when a person asks for it, not when a page is drawn: pass ``chart_png_later(...)`` to ``st.download_button``.
"""
from __future__ import annotations

from typing import Any, Callable


def chart_png(fig: Any, *, width: int, height: int, scale: float = 2) -> bytes:
    """PNG bytes of a Plotly figure, with MathJax off. A figure that is not a Plotly figure is drawn by its own ``to_image``."""
    if not hasattr(fig, "to_plotly_json"):
        return fig.to_image(format="png", width=width, height=height, scale=scale)
    import kaleido
    import plotly.io as pio

    options: dict[str, Any] = {"mathjax": False}
    if pio.defaults.plotlyjs:
        options["plotlyjs"] = pio.defaults.plotlyjs
    if pio.defaults.headers:
        options["headers"] = pio.defaults.headers
    return kaleido.calc_fig_sync(
        fig.to_dict(),
        opts={"format": "png", "width": width, "height": height, "scale": scale},
        topojson=pio.defaults.topojson,
        kopts=options,
    )


def chart_png_later(fig: Any, *, width: int, height: int, scale: float = 2) -> Callable[[], bytes]:
    """A function for ``st.download_button(data=...)``: the picture is drawn when the button is clicked."""
    return lambda: chart_png(fig, width=width, height=height, scale=scale)


def chart_html(fig: Any) -> str:
    """A whole HTML page for a Plotly figure with plotly.js inside it (no link to a CDN)."""
    return fig.to_html(full_html=True, include_plotlyjs=True)
