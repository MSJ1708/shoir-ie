---
paths:
  - "shoir_target_engines.py"
  - "shoir_remaining_tool_engines.py"
  - "shoir_ergonomics.py"
  - "shoir_human_factors.py"
  - "shoir_optimization.py"
  - "shoir_forecasting.py"
  - "shoir_engine_studio.py"
  - "shoir_experiment_engine.py"
  - "shoir_resilience_suite.py"
  - "industrial_platform.py"
  - "industrial_platform_excellence.py"
  - "aegis_*.py"
---

# Engineering calculations

- One engine per method. Look in `shoir_target_engines.py` before you write a formula into a screen.
- State the method, units, assumptions and limits in the result. Name a statistic by what it is: overall standard
  deviation gives Pp/Ppk, not Cp/Cpk.
- Validate against something independent: a published table, a hand calculation, a brute-force check or SciPy.
  Copying the code's own output into a test proves nothing.
- Add property tests where they fit: unit changes, monotonic limits, bounds, balance.
- Refuse missing, non-finite or inapplicable input. A missing sensor is "insufficient data", not zero.
- Optimisers report "optimal" only when it is proven: check PuLP `sol_status`, not only `status`, and check that the
  answer satisfies the constraints.
- Lifting, health, alarm and emergency outputs are screening aids. They never say "safe".
