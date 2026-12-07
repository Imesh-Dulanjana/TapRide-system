-- TapRide PostgreSQL schema (online-only).
--
-- GENERATED from the Alembic migration `backend/migrations/versions/0001_initial_online_only_schema.py`
-- with `alembic upgrade head --sql`. The migration is the source of truth: apply the schema with
--   cd backend && alembic upgrade head
-- and regenerate this file after changing the migration.
--
-- Offline synchronisation was removed by the updated specification: there is no
-- journey_events table, no pending_sync journey state and no sync/retry fields.


CREATE TABLE qr_nonces (
    nonce TEXT NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    used_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (nonce)
);

CREATE TABLE users (
    id BIGSERIAL NOT NULL, 
    role TEXT NOT NULL, 
    full_name TEXT NOT NULL, 
    mobile_enc TEXT NOT NULL, 
    mobile_hash VARCHAR(64) NOT NULL, 
    email TEXT, 
    nic_enc TEXT, 
    nic_hash VARCHAR(64), 
    password_hash TEXT NOT NULL, 
    status TEXT DEFAULT 'pending_verification' NOT NULL, 
    must_change_password BOOLEAN DEFAULT false NOT NULL, 
    token_version INTEGER DEFAULT '0' NOT NULL, 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_users_role CHECK (role IN ('passenger', 'conductor', 'driver', 'owner', 'admin')), 
    CONSTRAINT ck_users_status CHECK (status IN ('pending_verification', 'active', 'suspended')), 
    UNIQUE (email), 
    UNIQUE (mobile_hash), 
    UNIQUE (nic_hash)
);

CREATE INDEX idx_users_role_status ON users (role, status);

CREATE TABLE audit_logs (
    id BIGSERIAL NOT NULL, 
    actor_user_id BIGINT, 
    actor_name TEXT, 
    action TEXT NOT NULL, 
    category TEXT, 
    entity_type TEXT NOT NULL, 
    entity_id TEXT NOT NULL, 
    details TEXT, 
    before_data JSONB, 
    after_data JSONB, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(actor_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX idx_audit_created ON audit_logs (created_at DESC);

CREATE INDEX idx_audit_entity ON audit_logs (entity_type, entity_id);

CREATE TABLE bus_owners (
    id BIGSERIAL NOT NULL, 
    user_id BIGINT NOT NULL, 
    business_name TEXT NOT NULL, 
    brn TEXT, 
    status TEXT DEFAULT 'pending' NOT NULL, 
    review_note TEXT, 
    approved_by BIGINT, 
    approved_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_owner_status CHECK (status IN ('pending', 'approved', 'rejected', 'suspended')), 
    FOREIGN KEY(approved_by) REFERENCES users (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (brn), 
    UNIQUE (user_id)
);

CREATE TABLE email_notifications (
    id BIGSERIAL NOT NULL, 
    user_id BIGINT, 
    kind TEXT NOT NULL, 
    recipient TEXT, 
    subject TEXT NOT NULL, 
    html_body TEXT NOT NULL, 
    status TEXT DEFAULT 'queued' NOT NULL, 
    attempts INTEGER DEFAULT '0' NOT NULL, 
    last_error TEXT, 
    provider_message_id TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    sent_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_email_status CHECK (status IN ('queued', 'sent', 'failed', 'not_configured', 'no_recipient')), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX idx_email_status ON email_notifications (status, created_at DESC);

CREATE TABLE otp_codes (
    id BIGSERIAL NOT NULL, 
    user_id BIGINT NOT NULL, 
    purpose TEXT NOT NULL, 
    code_hash VARCHAR(64) NOT NULL, 
    attempts INTEGER DEFAULT '0' NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    consumed_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_otp_purpose CHECK (purpose IN ('register', 'password_reset')), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX idx_otp_user_purpose ON otp_codes (user_id, purpose);

CREATE TABLE passengers (
    id BIGSERIAL NOT NULL, 
    user_id BIGINT NOT NULL, 
    pass_key_hash TEXT, 
    pass_key_failures INTEGER DEFAULT '0' NOT NULL, 
    pass_key_locked_until TIMESTAMP WITH TIME ZONE, 
    low_balance_alerted BOOLEAN DEFAULT false NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id)
);

CREATE TABLE routes (
    id BIGSERIAL NOT NULL, 
    route_code TEXT NOT NULL, 
    name TEXT NOT NULL, 
    origin TEXT, 
    destination TEXT, 
    distance_km NUMERIC(6, 2), 
    max_fare_override NUMERIC(12, 2), 
    status TEXT DEFAULT 'active' NOT NULL, 
    created_by BIGINT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_routes_status CHECK (status IN ('active', 'inactive')), 
    CONSTRAINT ck_routes_distance CHECK (distance_km IS NULL OR distance_km > 0), 
    CONSTRAINT ck_routes_max_fare CHECK (max_fare_override IS NULL OR max_fare_override > 0), 
    FOREIGN KEY(created_by) REFERENCES users (id), 
    UNIQUE (route_code)
);

CREATE TABLE system_settings (
    id SMALLSERIAL NOT NULL, 
    data JSONB NOT NULL, 
    updated_by BIGINT, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_settings_singleton CHECK (id = 1), 
    FOREIGN KEY(updated_by) REFERENCES users (id)
);

CREATE TABLE crew_members (
    id BIGSERIAL NOT NULL, 
    user_id BIGINT NOT NULL, 
    owner_id BIGINT NOT NULL, 
    crew_role TEXT NOT NULL, 
    license_number TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT chk_driver_license CHECK (crew_role <> 'driver' OR license_number IS NOT NULL), 
    CONSTRAINT ck_crew_role CHECK (crew_role IN ('conductor', 'driver')), 
    FOREIGN KEY(owner_id) REFERENCES bus_owners (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id)
);

CREATE TABLE route_stages (
    id BIGSERIAL NOT NULL, 
    route_id BIGINT NOT NULL, 
    stage_order SMALLINT NOT NULL, 
    name TEXT NOT NULL, 
    distance_from_origin_km NUMERIC(6, 2), 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_stage_distance CHECK (distance_from_origin_km IS NULL OR distance_from_origin_km >= 0), 
    CONSTRAINT ck_stage_order CHECK (stage_order > 0), 
    FOREIGN KEY(route_id) REFERENCES routes (id) ON DELETE CASCADE, 
    CONSTRAINT uq_route_stage_identity UNIQUE (route_id, id), 
    CONSTRAINT uq_route_stage_name UNIQUE (route_id, name), 
    CONSTRAINT uq_route_stage_order UNIQUE (route_id, stage_order) DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE settlements (
    id BIGSERIAL NOT NULL, 
    batch_ref TEXT NOT NULL, 
    owner_id BIGINT NOT NULL, 
    period_month VARCHAR(7) NOT NULL, 
    gross_amount NUMERIC(12, 2) NOT NULL, 
    commission_amount NUMERIC(12, 2) NOT NULL, 
    tax_amount NUMERIC(12, 2) NOT NULL, 
    net_payout NUMERIC(12, 2) NOT NULL, 
    bank_account TEXT NOT NULL, 
    status TEXT NOT NULL, 
    gateway_reference TEXT, 
    created_by BIGINT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_settlements_status CHECK (status IN ('PROCESSING', 'COMPLETED', 'FAILED')), 
    FOREIGN KEY(created_by) REFERENCES users (id), 
    FOREIGN KEY(owner_id) REFERENCES bus_owners (id), 
    UNIQUE (batch_ref)
);

CREATE INDEX idx_settlements_period ON settlements (period_month);

CREATE TABLE wallets (
    id BIGSERIAL NOT NULL, 
    passenger_id BIGINT NOT NULL, 
    balance NUMERIC(12, 2) DEFAULT '0' NOT NULL, 
    held_balance NUMERIC(12, 2) DEFAULT '0' NOT NULL, 
    available_balance NUMERIC(12, 2) GENERATED ALWAYS AS (balance - held_balance) STORED NOT NULL, 
    currency VARCHAR(3) DEFAULT 'LKR' NOT NULL, 
    status TEXT DEFAULT 'active' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_wallets_status CHECK (status IN ('active', 'suspended', 'closed')), 
    CONSTRAINT ck_wallets_balance CHECK (balance >= 0), 
    CONSTRAINT wallets_hold_within_balance CHECK (held_balance <= balance), 
    CONSTRAINT ck_wallets_held CHECK (held_balance >= 0), 
    FOREIGN KEY(passenger_id) REFERENCES passengers (id) ON DELETE CASCADE, 
    UNIQUE (passenger_id)
);

CREATE TABLE buses (
    id BIGSERIAL NOT NULL, 
    owner_id BIGINT NOT NULL, 
    plate_number TEXT NOT NULL, 
    chassis_number TEXT NOT NULL, 
    route_id BIGINT, 
    seat_capacity SMALLINT NOT NULL, 
    status TEXT DEFAULT 'pending' NOT NULL, 
    review_note TEXT, 
    current_stage_id BIGINT, 
    current_stage_updated_at TIMESTAMP WITH TIME ZONE, 
    static_qr_version INTEGER DEFAULT '1' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_buses_status CHECK (status IN ('pending', 'active', 'inactive', 'suspended', 'rejected')), 
    CONSTRAINT ck_buses_capacity CHECK (seat_capacity > 0), 
    FOREIGN KEY(current_stage_id) REFERENCES route_stages (id) ON DELETE SET NULL, 
    FOREIGN KEY(owner_id) REFERENCES bus_owners (id) ON DELETE CASCADE, 
    FOREIGN KEY(route_id) REFERENCES routes (id) ON DELETE SET NULL, 
    UNIQUE (chassis_number), 
    UNIQUE (plate_number)
);

CREATE INDEX idx_buses_owner ON buses (owner_id, status);

CREATE TABLE stage_fares (
    id BIGSERIAL NOT NULL, 
    route_id BIGINT NOT NULL, 
    entry_stage_id BIGINT NOT NULL, 
    exit_stage_id BIGINT NOT NULL, 
    fare_amount NUMERIC(12, 2) NOT NULL, 
    effective_from TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    effective_to TIMESTAMP WITH TIME ZONE, 
    created_by BIGINT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT chk_stage_fares_window CHECK (effective_to IS NULL OR effective_to > effective_from), 
    CONSTRAINT chk_stage_fares_distinct CHECK (entry_stage_id <> exit_stage_id), 
    CONSTRAINT ck_stage_fares_amount CHECK (fare_amount > 0), 
    FOREIGN KEY(created_by) REFERENCES users (id), 
    CONSTRAINT fk_stage_fares_entry FOREIGN KEY(route_id, entry_stage_id) REFERENCES route_stages (route_id, id), 
    CONSTRAINT fk_stage_fares_exit FOREIGN KEY(route_id, exit_stage_id) REFERENCES route_stages (route_id, id), 
    FOREIGN KEY(route_id) REFERENCES routes (id)
);

CREATE INDEX idx_stage_fares_lookup ON stage_fares (route_id, entry_stage_id, exit_stage_id);

CREATE UNIQUE INDEX uq_stage_fare_current ON stage_fares (route_id, entry_stage_id, exit_stage_id) WHERE effective_to IS NULL;

CREATE TABLE topups (
    id BIGSERIAL NOT NULL, 
    reference UUID DEFAULT gen_random_uuid() NOT NULL, 
    wallet_id BIGINT NOT NULL, 
    amount NUMERIC(12, 2) NOT NULL, 
    currency VARCHAR(3) DEFAULT 'LKR' NOT NULL, 
    provider TEXT DEFAULT 'stripe' NOT NULL, 
    provider_session_id TEXT, 
    provider_payment_intent TEXT, 
    checkout_url TEXT, 
    status TEXT DEFAULT 'pending' NOT NULL, 
    failure_reason TEXT, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_topups_status CHECK (status IN ('pending', 'completed', 'failed', 'cancelled', 'expired')), 
    CONSTRAINT ck_topups_amount CHECK (amount > 0), 
    FOREIGN KEY(wallet_id) REFERENCES wallets (id) ON DELETE CASCADE, 
    UNIQUE (provider_session_id), 
    UNIQUE (reference)
);

CREATE INDEX idx_topups_wallet ON topups (wallet_id, created_at DESC);

CREATE TABLE cash_tickets (
    id BIGSERIAL NOT NULL, 
    client_reference UUID NOT NULL, 
    bus_id BIGINT NOT NULL, 
    route_id BIGINT NOT NULL, 
    conductor_id BIGINT NOT NULL, 
    from_stage_id BIGINT NOT NULL, 
    to_stage_id BIGINT NOT NULL, 
    fare_amount NUMERIC(12, 2) NOT NULL, 
    passenger_count SMALLINT DEFAULT '1' NOT NULL, 
    table_fare_amount NUMERIC(12, 2), 
    note TEXT, 
    issued_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_cash_fare CHECK (fare_amount > 0), 
    CONSTRAINT ck_cash_passengers CHECK (passenger_count > 0), 
    FOREIGN KEY(bus_id) REFERENCES buses (id) ON DELETE RESTRICT, 
    FOREIGN KEY(conductor_id) REFERENCES crew_members (id) ON DELETE RESTRICT, 
    FOREIGN KEY(from_stage_id) REFERENCES route_stages (id) ON DELETE RESTRICT, 
    FOREIGN KEY(route_id) REFERENCES routes (id) ON DELETE RESTRICT, 
    FOREIGN KEY(to_stage_id) REFERENCES route_stages (id) ON DELETE RESTRICT, 
    UNIQUE (client_reference)
);

CREATE INDEX idx_cash_tickets_bus_time ON cash_tickets (bus_id, issued_at DESC);

CREATE TABLE crew_assignments (
    id BIGSERIAL NOT NULL, 
    crew_id BIGINT NOT NULL, 
    bus_id BIGINT NOT NULL, 
    assigned_from DATE NOT NULL, 
    assigned_to DATE, 
    shift_label TEXT, 
    assigned_by BIGINT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT chk_assignment_window CHECK (assigned_to IS NULL OR assigned_to >= assigned_from), 
    FOREIGN KEY(assigned_by) REFERENCES users (id), 
    FOREIGN KEY(bus_id) REFERENCES buses (id) ON DELETE CASCADE, 
    FOREIGN KEY(crew_id) REFERENCES crew_members (id) ON DELETE CASCADE
);

CREATE INDEX idx_crew_assignments_bus ON crew_assignments (bus_id, assigned_to);

CREATE INDEX idx_crew_assignments_crew ON crew_assignments (crew_id, assigned_to);

CREATE TABLE journeys (
    id BIGSERIAL NOT NULL, 
    reference UUID DEFAULT gen_random_uuid() NOT NULL, 
    passenger_id BIGINT NOT NULL, 
    wallet_id BIGINT NOT NULL, 
    bus_id BIGINT NOT NULL, 
    route_id BIGINT NOT NULL, 
    entry_stage_id BIGINT NOT NULL, 
    exit_stage_id BIGINT, 
    entry_method TEXT NOT NULL, 
    exit_method TEXT, 
    entry_conductor_id BIGINT, 
    exit_conductor_id BIGINT, 
    entry_time TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    exit_time TIMESTAMP WITH TIME ZONE, 
    hold_amount NUMERIC(12, 2) DEFAULT '0' NOT NULL, 
    fare_amount NUMERIC(12, 2), 
    status TEXT DEFAULT 'initiated' NOT NULL, 
    exception_reason TEXT, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_journeys_entry_method CHECK (entry_method IN ('dynamic_qr', 'static_qr', 'conductor_qr', 'nic_passkey')), 
    CONSTRAINT ck_journeys_exit_method CHECK (exit_method IS NULL OR exit_method IN ('dynamic_qr', 'static_qr', 'conductor_qr', 'nic_passkey')), 
    CONSTRAINT ck_journeys_status CHECK (status IN ('initiated', 'in_progress', 'completed', 'exception')), 
    CONSTRAINT chk_journey_times CHECK (exit_time IS NULL OR exit_time >= entry_time), 
    CONSTRAINT ck_journeys_fare CHECK (fare_amount IS NULL OR fare_amount >= 0), 
    CONSTRAINT ck_journeys_hold CHECK (hold_amount >= 0), 
    FOREIGN KEY(bus_id) REFERENCES buses (id) ON DELETE RESTRICT, 
    FOREIGN KEY(entry_conductor_id) REFERENCES crew_members (id) ON DELETE SET NULL, 
    FOREIGN KEY(entry_stage_id) REFERENCES route_stages (id) ON DELETE RESTRICT, 
    FOREIGN KEY(exit_conductor_id) REFERENCES crew_members (id) ON DELETE SET NULL, 
    FOREIGN KEY(exit_stage_id) REFERENCES route_stages (id) ON DELETE RESTRICT, 
    FOREIGN KEY(passenger_id) REFERENCES passengers (id) ON DELETE RESTRICT, 
    FOREIGN KEY(route_id) REFERENCES routes (id) ON DELETE RESTRICT, 
    FOREIGN KEY(wallet_id) REFERENCES wallets (id) ON DELETE RESTRICT, 
    UNIQUE (reference)
);

CREATE INDEX idx_journeys_bus_time ON journeys (bus_id, entry_time DESC);

CREATE INDEX idx_journeys_passenger_time ON journeys (passenger_id, entry_time DESC);

CREATE INDEX idx_journeys_status ON journeys (status);

CREATE UNIQUE INDEX uq_journey_open_per_passenger ON journeys (passenger_id) WHERE status IN ('initiated', 'in_progress');

CREATE TABLE exception_cases (
    id BIGSERIAL NOT NULL, 
    case_type TEXT NOT NULL, 
    journey_id BIGINT NOT NULL, 
    raised_by BIGINT, 
    description TEXT NOT NULL, 
    status TEXT DEFAULT 'open' NOT NULL, 
    resolution TEXT, 
    resolution_note TEXT, 
    refund_amount NUMERIC(12, 2), 
    resolved_by BIGINT, 
    resolved_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_exception_type CHECK (case_type IN ('missed_exit', 'fare_dispute', 'fare_unavailable', 'same_stage_exit')), 
    CONSTRAINT ck_exception_status CHECK (status IN ('open', 'resolved', 'rejected')), 
    FOREIGN KEY(journey_id) REFERENCES journeys (id) ON DELETE RESTRICT, 
    FOREIGN KEY(raised_by) REFERENCES users (id), 
    FOREIGN KEY(resolved_by) REFERENCES users (id)
);

CREATE INDEX idx_exception_status ON exception_cases (status, created_at DESC);

CREATE UNIQUE INDEX uq_exception_open_per_journey ON exception_cases (journey_id, case_type) WHERE status = 'open';

CREATE TABLE receipts (
    id BIGSERIAL NOT NULL, 
    receipt_number TEXT NOT NULL, 
    journey_id BIGINT NOT NULL, 
    fare_amount NUMERIC(12, 2) NOT NULL, 
    hold_amount NUMERIC(12, 2) NOT NULL, 
    released_amount NUMERIC(12, 2) NOT NULL, 
    balance_after NUMERIC(12, 2) NOT NULL, 
    issued_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(journey_id) REFERENCES journeys (id) ON DELETE RESTRICT, 
    UNIQUE (journey_id), 
    UNIQUE (receipt_number)
);

CREATE TABLE wallet_holds (
    id BIGSERIAL NOT NULL, 
    wallet_id BIGINT NOT NULL, 
    journey_id BIGINT NOT NULL, 
    amount NUMERIC(12, 2) NOT NULL, 
    status TEXT DEFAULT 'active' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    released_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_wallet_holds_status CHECK (status IN ('active', 'released', 'captured')), 
    CONSTRAINT ck_wallet_holds_amount CHECK (amount > 0), 
    FOREIGN KEY(journey_id) REFERENCES journeys (id) ON DELETE CASCADE, 
    FOREIGN KEY(wallet_id) REFERENCES wallets (id) ON DELETE CASCADE, 
    UNIQUE (journey_id)
);

CREATE INDEX idx_wallet_holds_wallet ON wallet_holds (wallet_id, status);

CREATE TABLE wallet_transactions (
    id BIGSERIAL NOT NULL, 
    wallet_id BIGINT NOT NULL, 
    journey_id BIGINT, 
    topup_id BIGINT, 
    type TEXT NOT NULL, 
    amount NUMERIC(12, 2) NOT NULL, 
    balance_after NUMERIC(12, 2) NOT NULL, 
    held_after NUMERIC(12, 2) DEFAULT '0' NOT NULL, 
    status TEXT DEFAULT 'completed' NOT NULL, 
    reference UUID DEFAULT gen_random_uuid() NOT NULL, 
    description TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_wallet_tx_status CHECK (status IN ('completed', 'failed')), 
    CONSTRAINT ck_wallet_tx_type CHECK (type IN ('topup', 'fare', 'hold', 'hold_release', 'refund', 'adjustment')), 
    CONSTRAINT ck_wallet_tx_amount CHECK (amount > 0), 
    CONSTRAINT ck_wallet_tx_balance_after CHECK (balance_after >= 0), 
    CONSTRAINT ck_wallet_tx_held_after CHECK (held_after >= 0), 
    FOREIGN KEY(journey_id) REFERENCES journeys (id) ON DELETE SET NULL, 
    FOREIGN KEY(topup_id) REFERENCES topups (id) ON DELETE SET NULL, 
    FOREIGN KEY(wallet_id) REFERENCES wallets (id) ON DELETE CASCADE, 
    UNIQUE (reference)
);

CREATE INDEX idx_wallet_tx_journey ON wallet_transactions (journey_id);

CREATE INDEX idx_wallet_tx_wallet_time ON wallet_transactions (wallet_id, created_at DESC);


COMMIT;

