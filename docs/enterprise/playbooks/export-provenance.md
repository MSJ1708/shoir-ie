# Give a new export its release, source and units (playbook 17.17)

A file that leaves the app must say what made it, from what, in which units, and must not run anything when opened.

1. Write CSV with `safe_csv` and Excel with `excel_writer` from `shoir_safe_export.py`. Text that a spreadsheet would run becomes
   text. Do not use them for a file the app reads back as bytes to compare.
2. Name the file with `release_file_name`, so it says which release wrote it.
3. Put the unit in every column heading that is a quantity (for example "Cycle time (min)").
4. In a workbook or a report, add the source of the data, when it was made (with the time zone), the method and its assumptions
   and limits. Say "sample data" next to sample numbers.
5. Record the hand-off with `shoir_lineage` when the result feeds another module.
6. Give the user's own rows back unchanged apart from the above. An export must match the screen: compare the values in a test.
7. Add a test that opens the file (pandas or openpyxl) and checks the values, the headings and the release name, and one that
   puts "=1+1" in a text cell and checks that it stays text.
8. Run `PYTHONPATH=. python -m pytest -q tests/test_csv_release_name.py tests/test_safe_exports.py`.
