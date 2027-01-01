-- REVIEW ONLY. Puts back the permissive rule of migration 20261104192857. Use only if the restrictive rule broke something:
-- this opens every bucket other than the two named to anon and authenticated (R2-43).
DO $$
BEGIN
  DROP POLICY IF EXISTS private_subscription_payment_proofs_only_server ON storage.objects;
  CREATE POLICY private_subscription_payment_proofs_only_server
    ON storage.objects
    FOR ALL
    TO anon, authenticated
    USING (bucket_id <> 'subscription-payment-proofs' AND bucket_id <> 'shoir-industrial-datasets')
    WITH CHECK (bucket_id <> 'subscription-payment-proofs' AND bucket_id <> 'shoir-industrial-datasets');
END $$;
