---
paths:
  - ".github/**"
  - "Dockerfile"
  - ".streamlit/**"
  - "requirements.txt"
  - "docs/release/**"
  - "docs/enterprise/**"
---

# Release and evidence

- Report what ran, with numbers. "Passed locally" is not "verified in staging" or "in production".
- Only the owner deploys, merges, applies migrations, changes secrets or publishes.
- The edge function, the migrations and the app deploy separately. Say which one a change needs.
- Pin new workflow actions. Do not weaken a required check.
- Legal, pricing and marketing wording changes need the owner.
