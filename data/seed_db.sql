-- =============================================================================
-- DocOps-Agent PostgreSQL Schema & Mock Seed Data
-- Covers 4 business tables (suppliers, contracts, invoices, penalty_history)
-- plus ingestion_jobs, audit_logs, and read-only DB role (`docops_readonly`).
-- =============================================================================

CREATE TABLE IF NOT EXISTS suppliers (
    id SERIAL PRIMARY KEY,
    code VARCHAR(32) NOT NULL UNIQUE,
    name VARCHAR(255) NOT NULL,
    category VARCHAR(100) NOT NULL,
    risk_tier VARCHAR(20) NOT NULL CHECK (risk_tier IN ('LOW', 'MEDIUM', 'HIGH')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS contracts (
    id SERIAL PRIMARY KEY,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
    doc_id VARCHAR(64) NOT NULL UNIQUE,
    title VARCHAR(255) NOT NULL,
    department VARCHAR(64) NOT NULL,
    allowed_roles TEXT[] NOT NULL,
    effective_date DATE NOT NULL,
    expiry_date DATE NOT NULL,
    contract_value NUMERIC(18, 2) NOT NULL CHECK (contract_value >= 0),
    status VARCHAR(32) NOT NULL CHECK (status IN ('DRAFT', 'ACTIVE', 'EXPIRED', 'TERMINATED'))
);

CREATE TABLE IF NOT EXISTS penalty_history (
    id SERIAL PRIMARY KEY,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
    contract_id INTEGER NOT NULL REFERENCES contracts(id) ON DELETE CASCADE,
    incident_date DATE NOT NULL,
    reason TEXT NOT NULL,
    delay_days INTEGER NOT NULL CHECK (delay_days >= 0),
    penalty_amount NUMERIC(18, 2) NOT NULL CHECK (penalty_amount >= 0),
    resolved BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS invoices (
    id SERIAL PRIMARY KEY,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
    contract_id INTEGER NOT NULL REFERENCES contracts(id) ON DELETE CASCADE,
    invoice_date DATE NOT NULL,
    due_date DATE NOT NULL,
    amount NUMERIC(18, 2) NOT NULL CHECK (amount >= 0),
    payment_status VARCHAR(32) NOT NULL CHECK (payment_status IN ('PAID', 'PENDING', 'OVERDUE', 'DISPUTED'))
);

CREATE TABLE IF NOT EXISTS ingestion_jobs (
    job_id VARCHAR(64) PRIMARY KEY,
    doc_id VARCHAR(64) NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    storage_uri TEXT NOT NULL,
    department VARCHAR(64) NOT NULL,
    allowed_roles TEXT[] NOT NULL,
    status VARCHAR(32) NOT NULL CHECK (status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')),
    error_message TEXT,
    chunks_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id SERIAL PRIMARY KEY,
    thread_id VARCHAR(64) NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    user_role VARCHAR(64) NOT NULL,
    query_redacted TEXT NOT NULL,
    tools_called TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    llm_provider VARCHAR(64) NOT NULL DEFAULT '',
    cache_hit BOOLEAN NOT NULL DEFAULT FALSE,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    approval_status VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_contracts_supplier ON contracts(supplier_id);
CREATE INDEX IF NOT EXISTS idx_penalties_supplier_date ON penalty_history(supplier_id, incident_date DESC);
CREATE INDEX IF NOT EXISTS idx_invoices_supplier_status ON invoices(supplier_id, payment_status);
CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_doc_id ON ingestion_jobs(doc_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_thread ON audit_logs(thread_id);

-- Provision read-only SQL role for MCP query_contract_db tool
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'docops_readonly') THEN
        CREATE ROLE docops_readonly LOGIN PASSWORD 'docops_ro_pass';
    END IF;
END
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM docops_readonly;
GRANT USAGE ON SCHEMA public TO docops_readonly;
GRANT SELECT ON TABLE suppliers, contracts, penalty_history, invoices TO docops_readonly;

-- Reset and seed mock enterprise records (idempotent)
TRUNCATE TABLE penalty_history, invoices, contracts, suppliers RESTART IDENTITY CASCADE;

INSERT INTO suppliers (code, name, category, risk_tier) VALUES
    ('SUP-ABC', 'ABC Corp', 'Manufacturing & Equipment', 'HIGH'),
    ('SUP-XYZ', 'XYZ Logistics', 'Logistics & Freight', 'LOW'),
    ('SUP-DLT', 'Delta Tech', 'Enterprise SaaS', 'MEDIUM'),
    ('SUP-OMG', 'Omega Cloud', 'Cloud Infrastructure', 'LOW'),
    ('SUP-VNT', 'VinaTech Services', 'IT Maintenance', 'MEDIUM');

INSERT INTO contracts (
    supplier_id, doc_id, title, department, allowed_roles,
    effective_date, expiry_date, contract_value, status
) VALUES
    (
        1, 'cnt_2026_abc_01', 'Hop dong cung cap thiet bi cong nghiep ABC Corp 2026',
        'legal', ARRAY['legal', 'procurement', 'admin'],
        CURRENT_DATE - INTERVAL '15 days', CURRENT_DATE + INTERVAL '350 days',
        2500000000.00, 'DRAFT'
    ),
    (
        1, 'cnt_2025_abc_00', 'Hop dong cung cap linh kien ABC Corp 2025',
        'procurement', ARRAY['legal', 'procurement', 'admin'],
        CURRENT_DATE - INTERVAL '380 days', CURRENT_DATE - INTERVAL '15 days',
        1800000000.00, 'ACTIVE'
    ),
    (
        2, 'cnt_2026_xyz_01', 'Hop dong van chuyen kho van XYZ Logistics 2026',
        'procurement', ARRAY['procurement', 'operations', 'legal', 'admin'],
        CURRENT_DATE - INTERVAL '90 days', CURRENT_DATE + INTERVAL '275 days',
        950000000.00, 'ACTIVE'
    ),
    (
        3, 'cnt_2026_dlt_01', 'Hop dong phan mem ERP SaaS Delta Tech 2026',
        'it', ARRAY['it', 'legal', 'procurement', 'admin'],
        CURRENT_DATE - INTERVAL '60 days', CURRENT_DATE + INTERVAL '305 days',
        1400000000.00, 'ACTIVE'
    ),
    (
        4, 'cnt_2026_omg_01', 'Hop dong ha tang dam may Omega Cloud 2026',
        'it', ARRAY['it', 'legal', 'admin'],
        CURRENT_DATE - INTERVAL '120 days', CURRENT_DATE + INTERVAL '245 days',
        1100000000.00, 'ACTIVE'
    ),
    (
        5, 'cnt_2026_vnt_01', 'Hop dong bao tri he thong VinaTech Services 2026',
        'it', ARRAY['it', 'procurement', 'admin'],
        CURRENT_DATE - INTERVAL '200 days', CURRENT_DATE + INTERVAL '165 days',
        450000000.00, 'ACTIVE'
    );

-- Penalty history: ABC Corp has 4 delay incidents within the last 6 months
INSERT INTO penalty_history (
    supplier_id, contract_id, incident_date, reason, delay_days, penalty_amount, resolved
) VALUES
    (1, 2, CURRENT_DATE - INTERVAL '20 days', 'Giao cham lo thiet bi dot 4 vuot nguong SLA', 12, 65000000.00, FALSE),
    (1, 2, CURRENT_DATE - INTERVAL '55 days', 'Cham ban giao chung tu CO/CQ va lap dat', 9, 45000000.00, TRUE),
    (1, 2, CURRENT_DATE - INTERVAL '110 days', 'Giao thieu linh kien du phong dot 2', 7, 35000000.00, TRUE),
    (1, 2, CURRENT_DATE - INTERVAL '150 days', 'Cham tien do nghiem thu dot 1', 10, 40000000.00, TRUE),
    (1, 2, CURRENT_DATE - INTERVAL '240 days', 'Su co bao hanh cham phan hoi (ngoai 6 thang)', 6, 20000000.00, TRUE),
    (2, 3, CURRENT_DATE - INTERVAL '75 days', 'Cham giao hang tuyen mien Trung do bao', 2, 5000000.00, TRUE),
    (3, 4, CURRENT_DATE - INTERVAL '40 days', 'Downtime he thong vuot muc 99.5% trong thang', 1, 28000000.00, FALSE),
    (5, 6, CURRENT_DATE - INTERVAL '130 days', 'Cham thay the linh kien may chu du phong', 4, 12000000.00, TRUE);

INSERT INTO invoices (
    supplier_id, contract_id, invoice_date, due_date, amount, payment_status
) VALUES
    (1, 2, CURRENT_DATE - INTERVAL '45 days', CURRENT_DATE - INTERVAL '15 days', 450000000.00, 'DISPUTED'),
    (1, 2, CURRENT_DATE - INTERVAL '95 days', CURRENT_DATE - INTERVAL '65 days', 450000000.00, 'PAID'),
    (1, 2, CURRENT_DATE - INTERVAL '155 days', CURRENT_DATE - INTERVAL '125 days', 450000000.00, 'PAID'),
    (2, 3, CURRENT_DATE - INTERVAL '25 days', CURRENT_DATE + INTERVAL '5 days', 190000000.00, 'PENDING'),
    (2, 3, CURRENT_DATE - INTERVAL '85 days', CURRENT_DATE - INTERVAL '55 days', 190000000.00, 'PAID'),
    (3, 4, CURRENT_DATE - INTERVAL '35 days', CURRENT_DATE - INTERVAL '5 days', 350000000.00, 'OVERDUE'),
    (3, 4, CURRENT_DATE - INTERVAL '90 days', CURRENT_DATE - INTERVAL '60 days', 350000000.00, 'PAID'),
    (4, 5, CURRENT_DATE - INTERVAL '20 days', CURRENT_DATE + INTERVAL '10 days', 275000000.00, 'PENDING'),
    (4, 5, CURRENT_DATE - INTERVAL '80 days', CURRENT_DATE - INTERVAL '50 days', 275000000.00, 'PAID'),
    (5, 6, CURRENT_DATE - INTERVAL '50 days', CURRENT_DATE - INTERVAL '20 days', 112500000.00, 'PAID');
