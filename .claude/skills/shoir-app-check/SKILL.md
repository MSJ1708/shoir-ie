---
name: shoir-app-check
description: "Open any SHOIR-IE module in the real app without a browser or the live service, interact with it, and read what it shows. Use to confirm that a screen works, to reproduce a crash, or to check a sign-in, save or restore flow."
---

# Check a screen in the real app

`scripts/open_module.py` runs the real `app.py` with Streamlit's `AppTest`, signed in as a synthetic user, with the
account service replaced by an in-memory fake. Nothing reaches the network.

```bash
PYTHONPATH=. python .claude/skills/shoir-app-check/scripts/open_module.py "Slotting & Gantt"
PYTHONPATH=. python .claude/skills/shoir-app-check/scripts/open_module.py "Slotting & Gantt" --click btn_run_slotting_opt
```

For anything longer, import it:

```python
from open_module import open_module
at = open_module("Human Factors & Ergonomics (NIOSH)", tier="Enterprise Tier")
at.checkbox(key="hf_confirmed").check().run()
assert not at.exception
```

Always do a second interaction. A module can render once and vanish on the rerun, because the navigation section decides
what is shown. `open_module` opens each module in the section where search would put it.

A start takes about 8 seconds. Run several modules as separate processes, at most four at a time.
