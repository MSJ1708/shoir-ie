---
paths:
  - "app.py"
  - "pages/**"
  - "shoir_visual_system.py"
  - "shoir_application_shell.py"
  - "*_studio.py"
  - "shoir_human_factors.py"
---

# Screens

- Handle empty, loading, invalid, failed and success states. A failed calculation shows what to fix.
- Sample data says it is sample data, next to the numbers.
- Colour is never the only signal. Inputs have visible labels with units. Text keeps a 4.5:1 contrast.
- Write for an engineer in plain words. No hype, no internal names, no diagnostic dumps in the main view.
- Check a changed screen in the running app or with `AppTest`, including a second interaction: some bugs appear only
  on the rerun.
