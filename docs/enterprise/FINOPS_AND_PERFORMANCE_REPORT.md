# FinOps and performance report

Dated 2026-12-23. No cost data, billing export or production metrics were available, so **no cost or capacity figure is given**.

## Measured in this work (disposable machine, 4 cores)

- Full test suite: 2,248 tests in 6 minutes 27 seconds with four workers.
- Memory limits found and fixed in the snapshot reader: a small workspace could use 1.2 GB; after the fix the reviewer's cases peak at about 115 MB (reviewer's probes `mem2.py`).
- Customer SQL: three bounded-function calls that took 17 seconds now finish in well under a second; the time limit is 5 seconds per query.
- Page reruns: viewing a page again saves nothing (test). One page value (the table found for a module) depended on Streamlit's random order and caused an extra save under load; fixed.

## Not measured

Start-up time, concurrent users, size of real workspaces, Supabase usage, and AI cost. The value receipts in the app (ARC-10) show invented savings and are not evidence of cost reduction.

## Cost drivers to watch

Supabase storage and function calls grow with workspace size (up to 7.9 MB per save); the optional AI service is paid per request; the Streamlit host is billed by size. Setting any budget needs real usage data.
