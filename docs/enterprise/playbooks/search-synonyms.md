# Add a search word and check it (playbook 17.6)

Search finds modules and tools by name, other names, abbreviations and common spellings. Finding something never grants the right
to run it.

1. Write down the words the person typed and what they expected to open.
2. Try the query first. `find_modules` in `shoir_search.py` ranks modules; `find_tool` in `shoir_tool_registry.py` ranks tools.
3. Add the phrase to `_MODULE_WORDS` (module name as the key) or `_TOOL_WORDS` (tool ID as the key) in `shoir_search.py`.
   Do not add a phrase that means another module; a broad word makes every search worse.
4. A common misspelling goes in `_MISSPELLINGS`. A real word that looks like a typing error of another goes in
   `_NOT_TYPING_ERRORS`, so it is not "corrected".
5. Add the query and the expected result to `tests/test_search_and_recommendations.py` (modules) or
   `tests/test_shoir_tool_search.py` (tools). Run the test and see it fail before the change and pass after it.
6. Run the whole search set: `PYTHONPATH=. python -m pytest -q tests/test_search_patterns.py
   tests/test_search_and_recommendations.py tests/test_shoir_tool_search.py`.
7. Check that a result on a higher plan says which plan it needs.
