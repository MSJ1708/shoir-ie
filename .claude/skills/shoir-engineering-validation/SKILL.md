---
name: shoir-engineering-validation
description: "Validate a SHOIR-IE engineering calculation against an independent reference before trusting, changing or shipping it. Use for OEE, SPC, capability, Gage R&R, inventory, forecasting, scheduling, optimisation, economics, reliability and lifting tools."
---

# Validate an engineering calculation

1. **Find every copy.** Search for the method across the repository. The same formula often exists in `app.py`,
   `industrial_platform.py` and `shoir_target_engines.py`, and only one is right. Keep the tested one and call it from
   the rest.
2. **Write down the method:** name, source, variables with units, assumptions, and when it does not apply.
3. **Get the right answer from somewhere else:** a published worked example, a hand calculation with the steps shown,
   SciPy, or brute force on a small case. If you know a reference dataset only from memory, confirm it by reproducing a
   second published figure from it.
4. **Compare, then try to break it.** Zero, missing, negative, infinite and huge values; one record; unequal groups;
   different units; an input for which the method does not apply. Missing data is never zero.
5. **Check the label.** Is it Cp or Pp? A share of variance or of study variation? A 95% interval or a residual range?
   Proven optimal or best found?
6. **Test it.** One reference test with the working in a comment, one refusal test, and a property test where one fits
   (unit change, monotonic, bounded, balanced). Confirm that the reference test fails on the old code.
7. **Look at the screen.** Use the `shoir-app-check` skill. The method, units and limits are visible next to the number.
8. **Record it** in `docs/enterprise/ENGINEERING_METHODOLOGY_REGISTER.csv`. The status is "validated" only after someone
   other than the author has checked it.

Example: `tests/test_engineering_calculation_corrections.py`.
