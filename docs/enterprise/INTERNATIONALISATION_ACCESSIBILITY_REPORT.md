# Internationalisation and accessibility report

Dated 2026-12-30. No claim of WCAG conformance is made: no screen reader was used, and only some screens were checked.

## What was checked in a real browser

With a fake account service, on a local copy, never the live service (details in `TEST_EVIDENCE_INDEX.md`):

- axe-core WCAG A/AA on the screens visited, at desktop and phone size: the findings of earlier runs are fixed, and the last
  run reported none.
- Sign-in with the keyboard only, every Tab stop with a visible focus mark, upload through the real uploader, the sidebar
  links, and no sideways scrolling at phone width.

## Internationalisation

- All screen text is English and written in the code. There is no translation layer.
- Arabic text round-trips through saved workspaces and exports (tests use Arabic strings in snapshots and `instr`). Right-to-left layout was not worked on.
- Numbers, dates and units use Python defaults; currency is shown as USD (plan prices) and SAR in value receipts.
- Date and unit conventions per customer are not configurable.

## Accessibility

- The app relies on Streamlit's own widgets, which provide labels and focus handling.
- Added in this work: plain-language messages that name what failed and what to do; save status line in text (not colour only).
- Not checked: a screen reader, focus order in custom panels, chart alternatives (charts have no text equivalent), tables with many columns on small screens, and the screens that no run visited.

## Next steps

Run a screen-reader pass on sign-in, the module menu and one workbench page; add text summaries to charts; decide the first second language with the owner.
