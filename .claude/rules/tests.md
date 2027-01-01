---
paths:
  - "tests/**"
  - "pytest.ini"
  - "scripts/**"
---

# Tests

- A test must be able to fail. Avoid `>= 0`, "is not None" and searching the source for a string.
- Expected values come from outside the code under test, with the working shown.
- No network and no production service. Replace `durable_account_store._edge_call` with a fake.
- Use synthetic names. Use `tmp_path` for databases.
- Do not skip, delete or loosen a test to get a pass. If behaviour changed on purpose, say why in the commit.
