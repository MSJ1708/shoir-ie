---
name: shoir-streamlit
description: "Streamlit guidance for SHOIR-IE that matches the installed version. Use when writing or fixing a screen, widget state, forms, tabs, caching or reruns."
---

# Streamlit in SHOIR-IE

The installed Streamlit package ships its own skill, matched to its version. Read the page you need from it:

```bash
python - <<'PY'
import pathlib, streamlit
print(pathlib.Path(streamlit.__file__).parent / ".agents/skills/developing-with-streamlit")
PY
```

Read only. Do not run `streamlit skills`, install anything, or restyle code you were not asked to change.

What has caused bugs here:

- The whole script runs again on every click. A result shown inside `if st.button(...)` disappears on the next click;
  keep it in `st.session_state`.
- Setting `st.session_state` for a button, form-submit, file-uploader or data-editor key before it is drawn raises an
  error. Saved workspaces must not contain those keys.
- Changing a widget's state after it is drawn raises an error. Set it before, or in a callback.
- `st.stop()` skips everything below it, including the final save.
- `st.cache_data` and module variables are shared by all customers. Pass the owner as an argument, or do not cache.
- Set widths with `width="stretch"` or `width="content"`. `use_container_width` is deprecated; a test rejects it.
