-- QA 5.3 fixes (ADR-0052, 5.3 notes). SYNTHETIC data only.

-- M1: the stored device credential is an HMAC under the bank's device key of what the app
-- sends at login, never that value itself. Rows written before hold the plain digest and
-- cannot be converted here (the key is not in the database): their installs are unbound,
-- their sessions revoked and held pending credentials cleared, so each install binds again.
ALTER TABLE bank_binding RENAME COLUMN secret_sha256 TO credential_hmac;
ALTER TABLE bank_pending RENAME COLUMN secret_sha256 TO credential_hmac;
UPDATE bank_session SET revoked_at = now()
    WHERE revoked_at IS NULL
      AND binding_id IN (SELECT binding_id FROM bank_binding WHERE unbound_at IS NULL);
UPDATE bank_binding SET unbound_at = now() WHERE unbound_at IS NULL;
UPDATE bank_pending SET status = 'failed' WHERE status = 'pending' AND credential_hmac IS NOT NULL;
UPDATE bank_pending SET credential_hmac = NULL WHERE credential_hmac IS NOT NULL;

-- m7: staleness of an in-progress idempotency record runs from its current owner's claim.
ALTER TABLE bank_idempotency ADD COLUMN claimed_at timestamptz;

-- m4: where a review came from; a challenge-originated one without an orchestrator case ends.
ALTER TABLE bank_operation ADD COLUMN review_origin text;
