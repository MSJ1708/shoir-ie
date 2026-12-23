# Internationalisation and accessibility report

Dated 2026-12-23. **Assessment from code only.** No screen was opened in a real browser, and no screen reader, keyboard-only, contrast or small-screen test was run, so no claim of WCAG conformance is made.

## Internationalisation

- All screen text is English and written in the code. There is no translation layer.
- Arabic text round-trips through saved workspaces and exports (tests use Arabic strings in snapshots and `instr`). Right-to-left layout was not worked on.
- Numbers, dates and units use Python defaults; currency is shown as USD (plan prices) and SAR in value receipts.
- Date and unit conventions per customer are not configurable.

## Accessibility

- The app relies on Streamlit's own widgets, which provide labels and focus handling.
- Added in this work: plain-language messages that name what failed and what to do; save status line in text (not colour only).
- Not checked: colour contrast of custom HTML blocks, focus order in custom panels, chart alternatives (charts have no text equivalent), tables with many columns on small screens.

## Next steps

Run a keyboard and screen-reader pass on sign-in, the module menu and one workbench page; add text summaries to charts; decide the first second language with the owner.
