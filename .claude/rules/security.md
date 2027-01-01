---
paths:
  - "app.py"
  - "pages/**"
  - "shoir_connector_guard.py"
  - "shoir_rest_connector.py"
  - "shoir_enterprise_layer.py"
  - "shoir_enterprise_integration.py"
  - "shoir_workspace_rbac.py"
  - "supabase/functions/**"
---

# Security

- Identity comes from the signed-in session (`current_user`, `user_role`, `user_tier`), never from a form field, a
  restored key or a workspace name.
- Each page in `pages/` checks sign-in before it reads or shows anything.
- Outbound requests, SQL connectors and connector secrets go through `shoir_connector_guard.py`. Do not call
  `requests` or open a database from a user-supplied address anywhere else.
- User text in `unsafe_allow_html` goes through `html.escape`. Exported spreadsheet cells must not become formulas.
- Test isolation with two synthetic accounts. Never use the administrator or a customer account, or production.
- Do not print or commit secrets.
