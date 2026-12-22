---
paths:
  - "supabase/functions/**"
  - "shoir_rest_connector.py"
  - "durable_account_store.py"
  - "shoir_connector_guard.py"
  - "enterprise_engine.py"
---

# APIs and connectors

- Edge-function actions authenticate, bound the body size, validate types and return generic server errors.
- Client code treats every non-`ok` answer as a failure, including an expired subscription.
- Keep the edge function and its Python client backward compatible: they deploy separately.
- Connectors are read-only. Never write to an ERP, MES, OPC UA server or controller.
- Show the real response. Do not print "200 OK" or "connected" without a call that returned it.
