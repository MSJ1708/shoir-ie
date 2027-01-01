# Account function: this branch against staging (2026-12-30)

Compared: `supabase/functions/shoir-persistence/index.ts` here, and the code staging runs (version 15, commit
`96029ce3`). Read only; nothing was deployed.

| Actions | In this branch | On staging | Called by this branch's app |
|---|---|---|---|
| `account_exists`, `login`, `logout`, `register_request`, `renew_request`, `referral_summary_session`, `workspace_load`, `workspace_save` | yes | yes | yes |
| `admin_approve_latest_session`, `admin_approve_session`, `admin_approve_target_session`, `admin_decline_session`, `admin_list_requests_session`, `admin_payment_proof_url_session` | yes | yes | yes |
| `change_password` | yes | **no** | yes |
| `session_entitlement` | no | yes | no |
| `platform_record_list`, `platform_record_save` | no | yes | no |
| `dataset_upload_create`, `dataset_version_register`, `dataset_version_finalize`, `dataset_download_url` | no | yes | no |
| `org_create_session`, `org_list_session`, `org_workspace_create_session`, `org_workspace_list_session`, `org_workspace_archive_session`, `org_member_list_session`, `org_member_remove_session`, `org_member_role_set_session`, `org_owner_transfer_session`, `org_invitation_create_session`, `org_invitation_accept_session`, `org_invitation_list_session`, `org_invitation_revoke_session`, `org_audit_list_session` | no | yes | no |

**What follows from this**

- Against staging as it is, "change password" in this branch's app cannot work: the action is unknown there.
- Deploying this branch's function to staging removes 21 actions.
- The proposed patch (`proposed_functions/`) gives staging `change_password` and the other missing December fixes
  without removing an action. It refuses the Research Pack on its own at registration and renewal, which the November
  app offers.

**Not shown:** whether anything other than this branch's app calls the 21 actions; how they behave against a real
database. The patch's tests use an in-memory stand-in and cover only some of their checks.
