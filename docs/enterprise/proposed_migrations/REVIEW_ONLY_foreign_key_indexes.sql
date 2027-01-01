-- REVIEW ONLY. Not applied to any database. Do not apply without the owner's approval.
--
-- Adds the six indexes that the Supabase performance advisor reported as missing on the staging project on 2027-01-01
-- (information level). Each covers one foreign key to shoir_accounts. The organisation tables exist only on staging:
-- no migration file on this branch creates them (MIGRATION_RECONCILIATION.md), so run this after those are recovered.
--
-- The advisor also reported 24 indexes as unused. None is dropped: staging has too little traffic to judge that.
-- A plain CREATE INDEX blocks writes to the table while it builds.
--
-- Rollback: REVIEW_ONLY_foreign_key_indexes_ROLLBACK.sql
begin;
create index if not exists shoir_org_audit_events_actor_fk_idx on public.shoir_organization_audit_events (actor_username_lc);
create index if not exists shoir_org_audit_events_subject_fk_idx on public.shoir_organization_audit_events (subject_username_lc);
create index if not exists shoir_org_invitations_accepted_by_fk_idx on public.shoir_organization_invitations (accepted_by_username_lc);
create index if not exists shoir_org_invitations_created_by_fk_idx on public.shoir_organization_invitations (created_by_username_lc);
create index if not exists shoir_org_memberships_invited_by_fk_idx on public.shoir_organization_memberships (invited_by_username_lc);
create index if not exists shoir_org_workspaces_created_by_fk_idx on public.shoir_organization_workspaces (created_by_username_lc);
commit;
