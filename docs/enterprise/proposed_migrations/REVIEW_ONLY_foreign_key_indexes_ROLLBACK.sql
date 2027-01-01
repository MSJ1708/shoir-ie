-- REVIEW ONLY. Removes only the six indexes that REVIEW_ONLY_foreign_key_indexes.sql adds.
begin;
drop index if exists public.shoir_org_audit_events_actor_fk_idx;
drop index if exists public.shoir_org_audit_events_subject_fk_idx;
drop index if exists public.shoir_org_invitations_accepted_by_fk_idx;
drop index if exists public.shoir_org_invitations_created_by_fk_idx;
drop index if exists public.shoir_org_memberships_invited_by_fk_idx;
drop index if exists public.shoir_org_workspaces_created_by_fk_idx;
commit;
