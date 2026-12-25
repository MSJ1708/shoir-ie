"""Show the first rows of a table and say so when rows are left out."""
from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st


def show_first(frame: pd.DataFrame, limit: int, **options: Any) -> None:
    """``st.dataframe`` for at most ``limit`` rows, with a line below it when the table has more."""
    st.dataframe(frame.head(limit), **options)
    if len(frame) > limit:
        st.caption(f"Showing the first {limit:,} of {len(frame):,} rows.")
