-- Orla bank (ADR-0052): its own database. SYNTHETIC data only.
-- Facts are append-only: the ledger, login records and the demo event log reject UPDATE,
-- DELETE and TRUNCATE. The balance is the sum of a customer's ledger entries.

CREATE TABLE bank_customer (
    customer_no      integer PRIMARY KEY,
    handle           text NOT NULL UNIQUE,
    name             text NOT NULL,
    cpf              char(11) NOT NULL UNIQUE,
    phone            text NOT NULL,
    email            text NOT NULL,
    account_number   text NOT NULL UNIQUE,
    password_hash    text,
    credit_limit_brl numeric(12, 2) NOT NULL,
    identity_id      text UNIQUE,
    created_at       timestamptz NOT NULL,
    failed_logins    integer NOT NULL DEFAULT 0,
    locked_until     timestamptz
);

CREATE TABLE bank_binding (
    binding_id    uuid PRIMARY KEY,
    customer_no   integer NOT NULL REFERENCES bank_customer (customer_no),
    install_id    uuid NOT NULL,
    secret_sha256 char(64) NOT NULL,
    bound_at      timestamptz NOT NULL,
    last_seen_at  timestamptz NOT NULL,
    unbound_at    timestamptz
);
CREATE UNIQUE INDEX bank_binding_active_install
    ON bank_binding (customer_no, install_id) WHERE unbound_at IS NULL;

CREATE TABLE bank_session (
    token_sha256 char(64) PRIMARY KEY,
    customer_no  integer NOT NULL REFERENCES bank_customer (customer_no),
    binding_id   uuid NOT NULL REFERENCES bank_binding (binding_id),
    created_at   timestamptz NOT NULL,
    last_seen_at timestamptz NOT NULL,
    revoked_at   timestamptz
);
CREATE INDEX bank_session_binding ON bank_session (binding_id);

CREATE TABLE bank_operation (
    operation_id    uuid PRIMARY KEY,
    customer_no     integer NOT NULL REFERENCES bank_customer (customer_no),
    kind            text NOT NULL,
    event_id        uuid NOT NULL UNIQUE,
    amount_brl      numeric(12, 2) NOT NULL,
    details         jsonb NOT NULL,
    status          text NOT NULL,
    created_at      timestamptz NOT NULL,
    updated_at      timestamptz NOT NULL,
    why_category    text,
    review_deadline timestamptz,
    result          text
);
CREATE INDEX bank_operation_customer ON bank_operation (customer_no, created_at);

CREATE TABLE bank_pending (
    pending_id         uuid PRIMARY KEY,
    kind               text NOT NULL,
    event_id           uuid NOT NULL,
    challenge_id       uuid NOT NULL UNIQUE,
    why_category       text NOT NULL,
    created_at         timestamptz NOT NULL,
    expires_at         timestamptz NOT NULL,
    status             text NOT NULL,
    customer_no        integer,
    identity_id        text,
    operation_id       uuid REFERENCES bank_operation (operation_id),
    binding_id         uuid,
    flow_token_sha256  char(64),
    install_id         uuid,
    secret_sha256      char(64),
    replace_binding_id uuid,
    scenario           text
);

CREATE TABLE bank_ledger_entry (
    seq          bigserial PRIMARY KEY,
    entry_id     uuid NOT NULL UNIQUE,
    customer_no  integer NOT NULL REFERENCES bank_customer (customer_no),
    kind         text NOT NULL,
    amount_brl   numeric(12, 2) NOT NULL,
    created_at   timestamptz NOT NULL,
    operation_id uuid
);
CREATE INDEX bank_ledger_customer ON bank_ledger_entry (customer_no, seq);

CREATE TABLE bank_login_record (
    seq         bigserial NOT NULL,
    record_id   uuid PRIMARY KEY,
    customer_no integer NOT NULL REFERENCES bank_customer (customer_no),
    occurred_at timestamptz NOT NULL,
    result      text NOT NULL,
    binding_id  uuid,
    factor      text,
    region      text
);
CREATE INDEX bank_login_customer ON bank_login_record (customer_no, occurred_at);

CREATE TABLE bank_event_log (
    seq             bigserial PRIMARY KEY,
    event_id        uuid NOT NULL,
    occurred_at     timestamptz NOT NULL,
    use_case        text NOT NULL,
    outcome         text NOT NULL,
    customer_no     integer,
    amount_brl      numeric(12, 2),
    why_category    text,
    review_deadline timestamptz,
    scenario        text
);
CREATE INDEX bank_event_customer ON bank_event_log (customer_no, occurred_at);

CREATE TABLE bank_idempotency (
    scope       text NOT NULL,
    key         text NOT NULL,
    fingerprint char(64) NOT NULL,
    state       text NOT NULL,
    started_at  timestamptz NOT NULL,
    status_code integer,
    body        jsonb,
    PRIMARY KEY (scope, key)
);

CREATE FUNCTION bank_forbid_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER bank_ledger_append_only BEFORE UPDATE OR DELETE ON bank_ledger_entry
    FOR EACH ROW EXECUTE FUNCTION bank_forbid_mutation();
CREATE TRIGGER bank_ledger_no_truncate BEFORE TRUNCATE ON bank_ledger_entry
    FOR EACH STATEMENT EXECUTE FUNCTION bank_forbid_mutation();
CREATE TRIGGER bank_login_append_only BEFORE UPDATE OR DELETE ON bank_login_record
    FOR EACH ROW EXECUTE FUNCTION bank_forbid_mutation();
CREATE TRIGGER bank_login_no_truncate BEFORE TRUNCATE ON bank_login_record
    FOR EACH STATEMENT EXECUTE FUNCTION bank_forbid_mutation();
CREATE TRIGGER bank_event_append_only BEFORE UPDATE OR DELETE ON bank_event_log
    FOR EACH ROW EXECUTE FUNCTION bank_forbid_mutation();
CREATE TRIGGER bank_event_no_truncate BEFORE TRUNCATE ON bank_event_log
    FOR EACH STATEMENT EXECUTE FUNCTION bank_forbid_mutation();
