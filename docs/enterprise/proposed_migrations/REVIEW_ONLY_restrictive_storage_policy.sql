-- REVIEW ONLY. Not applied to any database. Do not move into supabase/migrations without the owner's approval (R2-43).
--
-- The November dataset migration (20261104192857, on the feature branch and applied on staging) drops the rule
-- private_subscription_payment_proofs_only_server on storage.objects and creates it again without AS RESTRICTIVE. A rule
-- without it is permissive: instead of taking the two private buckets away from anon and authenticated, it gives them every
-- other bucket, to read, add, change and delete. On 2026-12-30 staging held only the two private buckets, so no file was
-- reachable that way. A third bucket would be open to anyone with the publishable key.
--
-- Before running: look for other rules on storage.objects. With this one restrictive and no permissive rule, the browser
-- roles reach no file in any bucket. The application uses the server role, which these rules do not limit.
--
-- Rollback: REVIEW_ONLY_restrictive_storage_policy_ROLLBACK.sql (it opens the other buckets again).
DO $$
BEGIN
  DROP POLICY IF EXISTS private_subscription_payment_proofs_only_server ON storage.objects;
  CREATE POLICY private_subscription_payment_proofs_only_server
    ON storage.objects
    AS RESTRICTIVE
    FOR ALL
    TO anon, authenticated
    USING (bucket_id <> 'subscription-payment-proofs' AND bucket_id <> 'shoir-industrial-datasets')
    WITH CHECK (bucket_id <> 'subscription-payment-proofs' AND bucket_id <> 'shoir-industrial-datasets');
END $$;
