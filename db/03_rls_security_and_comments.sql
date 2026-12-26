-- db/03_rls_security_and_comments.sql
-- Run as PostgreSQL superuser (e.g., postgres) AFTER schema.sql and seed_data.sql

-- 1. Create dedicated non-superuser read-only role (superusers bypass RLS!)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'mcp_store_readonly') THEN
        CREATE ROLE mcp_store_readonly NOINHERIT LOGIN PASSWORD 'ChangeMe_StrongReadOnly_2026!';
    END IF;
END $$;

REVOKE ALL ON SCHEMA public FROM mcp_store_readonly;
GRANT USAGE ON SCHEMA public TO mcp_store_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO mcp_store_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO mcp_store_readonly;

-- 2. Force all 4 manager views to execute with caller privileges (PostgreSQL 15+)
--    Without this, views run as the table owner and silently bypass RLS!
ALTER VIEW v_live_stock          SET (security_invoker = true);
ALTER VIEW v_daily_product_sales SET (security_invoker = true);
ALTER VIEW v_sales_per_minute    SET (security_invoker = true);
ALTER VIEW v_expiring_soon       SET (security_invoker = true);

-- 3. Enable Row-Level Security on all tenant-scoped tables
ALTER TABLE dark_stores                ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_inventory            ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_batches          ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders                     ENABLE ROW LEVEL SECURITY;
ALTER TABLE order_items                ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_minute_snapshots ENABLE ROW LEVEL SECURITY;

-- 4. Drop & recreate tenant isolation policies (idempotent)
DROP POLICY IF EXISTS rls_dark_stores   ON dark_stores;
DROP POLICY IF EXISTS rls_inventory     ON store_inventory;
DROP POLICY IF EXISTS rls_batches       ON inventory_batches;
DROP POLICY IF EXISTS rls_orders        ON orders;
DROP POLICY IF EXISTS rls_order_items   ON order_items;
DROP POLICY IF EXISTS rls_snapshots     ON inventory_minute_snapshots;

CREATE POLICY rls_dark_stores ON dark_stores FOR SELECT TO mcp_store_readonly
    USING (store_id = NULLIF(current_setting('app.current_store_id', true), '')::INT);

CREATE POLICY rls_inventory ON store_inventory FOR SELECT TO mcp_store_readonly
    USING (store_id = NULLIF(current_setting('app.current_store_id', true), '')::INT);

CREATE POLICY rls_batches ON inventory_batches FOR SELECT TO mcp_store_readonly
    USING (store_id = NULLIF(current_setting('app.current_store_id', true), '')::INT);

CREATE POLICY rls_orders ON orders FOR SELECT TO mcp_store_readonly
    USING (store_id = NULLIF(current_setting('app.current_store_id', true), '')::INT);

CREATE POLICY rls_order_items ON order_items FOR SELECT TO mcp_store_readonly
    USING (
        EXISTS (
            SELECT 1 FROM orders o
            WHERE o.order_id = order_items.order_id
              AND o.store_id = NULLIF(current_setting('app.current_store_id', true), '')::INT
        )
    );

CREATE POLICY rls_snapshots ON inventory_minute_snapshots FOR SELECT TO mcp_store_readonly
    USING (store_id = NULLIF(current_setting('app.current_store_id', true), '')::INT);

-- 5. Semantic comments inside PostgreSQL for Tier-2 SQL grounding
COMMENT ON TABLE orders IS 'Store orders. ALWAYS exclude status = ''CANCELLED'' for net revenue and valid order counts. delivery_minutes is NULL when status = ''CANCELLED''.';
COMMENT ON VIEW v_sales_per_minute IS 'CAUTION: Does not filter out CANCELLED orders. Query orders + order_items with status <> ''CANCELLED'' for valid sales velocity.';
COMMENT ON COLUMN products.cost_price IS 'Procurement unit cost in INR. Gross profit per line = quantity * (order_items.unit_price - products.cost_price).';