# Add a file type or a column check (playbook 17.7)

Every upload is data from outside. It is checked before it is read, and a row that fails is reported, not dropped in silence.

## A new file type

1. Add the type to the `type=[...]` list of the `st.file_uploader` that needs it. A screen with no list takes any file and is not
   checked for content, so give it a list.
2. Add how such a file starts to `_STARTS` (or `_TEXT` for text) in `shoir_upload_checks.py`, from the format's published
   description, with a test in `tests/test_upload_checks.py` for a real file and for a renamed one.
3. Read it with a library that is already installed. Ask before adding one.
4. Bound it: size, rows and columns, and time. `shoir_safe_archive` guards zip-based files.
5. Add a failing case test: an empty file, a truncated file, a file of another kind.

## A new column check

1. Name the column, its unit and the allowed range. Convert units where the file is read, not later.
2. Refuse a missing, non-finite or impossible value with the row number and the reason. A missing reading is "insufficient data",
   never zero.
3. Show how many rows were read and how many were refused.
4. Keep formulas out of exports: write them through `shoir_safe_export`.
5. Add tests with a good file and with each bad row, and record the hand-off to other modules in
   `docs/enterprise/WORKBENCH_AND_DATA_LINEAGE.md`.

## Limits

The content check is a check of the file's kind. It is not a virus scan.
