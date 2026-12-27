# FinOps and performance report

Dated 2026-12-23. No cost data, billing export or production metrics were available, so **no cost or capacity figure is given**.

## Measured in this work (disposable machine, 4 cores)

- Full test suite: 2,248 tests in 6 minutes 27 seconds with four workers.
- Memory limits found and fixed in the snapshot reader: a small workspace could use 1.2 GB; after the fix the reviewer's cases peak at about 115 MB (reviewer's probes `mem2.py`).
- Customer SQL: three bounded-function calls that took 17 seconds now finish in well under a second; the time limit is 5 seconds per query.
- Page reruns: viewing a page again saves nothing (test). One page value (the table found for a module) depended on Streamlit's random order and caused an extra save under load; fixed.

## Several people at once (2026-12-25)

`python scripts/local_load_check.py --people 1 5 10 20 --reruns 3`: this machine, 4 cores, the start page after sign-in, a stand-in account service, a pause of 1 to 3 seconds between clicks.

| People | First page, median | Rerun, median | Rerun, 95th percentile | Memory |
|---|---|---|---|---|
| 1 | 0.35 s | 0.32 s | 0.33 s | 301 MB |
| 5 | 1.36 s | 0.32 s | 0.62 s | 366 MB |
| 10 | 4.17 s | 1.51 s | 2.74 s | 394 MB |
| 20 | 7.57 s | 4.76 s | 6.62 s | 362 MB |

No session received the name of another account. A copy with a planted leak was detected. Heavy modules, saved workspaces and the hosted service were not measured.

## Measured again, with the compiled script kept (2026-12-27)

The load check ran `app.py` with `runpy`, which compiles its 11,000 lines again on every rerun (compiling the file once took 0.10 s on this machine, measured with `compile()` alone). A hosted Streamlit server keeps the compiled script, so the check now does the same. Both versions were run one after the other on this machine (4 cores, the same options, one run each, so the figures vary from run to run):

| People | Rerun, median, compiled every time | Rerun, median, compiled once | Rerun, 95th percentile, compiled once | First page, median, compiled once |
|---|---|---|---|---|
| 1 | 0.21 s | 0.17 s | 0.18 s | 0.23 s |
| 5 | 0.36 s | 0.17 s | 0.33 s | 0.51 s |
| 10 | 0.68 s | 0.27 s | 0.53 s | 2.01 s |
| 20 | 3.51 s | 2.02 s | 2.64 s | 6.0 s |

No session received the name of another account in either run. Compiling once explains only part of the difference: the old method, measured again on 2026-12-27, was also faster than on 2026-12-25 (3.5 s against 4.8 s at 20 people), and the cause of that was not isolated (another run, the state of the machine, or later code changes). At 20 people one rerun still takes about 2 s on this machine. The hosted service has other cores and was not measured.

## Not measured

Start-up time, the hosted service, size of real workspaces, Supabase usage, and AI cost. The value receipts in the app (ARC-10) show invented savings and are not evidence of cost reduction.

## Cost drivers to watch

Supabase storage and function calls grow with workspace size (up to 7.9 MB per save); the optional AI service is paid per request; the Streamlit host is billed by size. Setting any budget needs real usage data.
