-- Extra database for integration tests (make test-integration). Synthetic data only.
CREATE DATABASE orchestrator_test;

-- The simulated bank (ADR-0052): its own role and database on the same server, and its
-- test database (make bank-test). Public SYNTHETIC local credentials.
CREATE ROLE bank LOGIN PASSWORD 'bank';
CREATE DATABASE bank OWNER bank;
CREATE DATABASE bank_test OWNER bank;
