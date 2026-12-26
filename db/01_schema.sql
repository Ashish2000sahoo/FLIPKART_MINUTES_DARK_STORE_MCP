-- Flipkart Minutes: dark-store inventory & supply chain demo schema (PostgreSQL)
DROP VIEW  IF EXISTS v_live_stock, v_expiring_soon, v_daily_product_sales, v_sales_per_minute CASCADE;
DROP TABLE IF EXISTS inventory_minute_snapshots, order_items, orders, inventory_batches,
                     store_inventory, products, suppliers, dark_stores CASCADE;

CREATE TABLE dark_stores (
    store_id      SERIAL PRIMARY KEY,
    store_name    VARCHAR(100) NOT NULL,
    city          VARCHAR(50)  NOT NULL,
    pincode       CHAR(6)      NOT NULL,
    manager_name  VARCHAR(80)  NOT NULL,
    capacity_units INT         NOT NULL CHECK (capacity_units > 0),
    is_active     BOOLEAN      NOT NULL DEFAULT TRUE
);

CREATE TABLE suppliers (
    supplier_id    SERIAL PRIMARY KEY,
    supplier_name  VARCHAR(100) NOT NULL,
    city           VARCHAR(50)  NOT NULL,
    lead_time_hours INT         NOT NULL CHECK (lead_time_hours > 0),
    reliability_score NUMERIC(3,2) CHECK (reliability_score BETWEEN 0 AND 1)
);

CREATE TABLE products (
    product_id      SERIAL PRIMARY KEY,
    sku             VARCHAR(20)  NOT NULL UNIQUE,
    product_name    VARCHAR(120) NOT NULL,
    category        VARCHAR(50)  NOT NULL,
    brand           VARCHAR(60)  NOT NULL,
    unit            VARCHAR(20)  NOT NULL,
    mrp             NUMERIC(10,2) NOT NULL CHECK (mrp > 0),
    cost_price      NUMERIC(10,2) NOT NULL CHECK (cost_price > 0),
    shelf_life_days INT NOT NULL CHECK (shelf_life_days > 0),
    supplier_id     INT NOT NULL REFERENCES suppliers(supplier_id)
);

CREATE TABLE store_inventory (          -- current (live) stock per store per product
    store_id      INT NOT NULL REFERENCES dark_stores(store_id),
    product_id    INT NOT NULL REFERENCES products(product_id),
    qty_available INT NOT NULL CHECK (qty_available >= 0),
    reorder_level INT NOT NULL,
    max_stock     INT NOT NULL,
    last_updated  TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY (store_id, product_id)
);

CREATE TABLE inventory_batches (        -- batch-level stock with expiry
    batch_id      SERIAL PRIMARY KEY,
    store_id      INT NOT NULL REFERENCES dark_stores(store_id),
    product_id    INT NOT NULL REFERENCES products(product_id),
    batch_no      VARCHAR(30) NOT NULL,
    received_qty  INT NOT NULL CHECK (received_qty > 0),
    remaining_qty INT NOT NULL CHECK (remaining_qty >= 0),
    mfg_date      DATE NOT NULL,
    expiry_date   DATE NOT NULL,
    received_at   TIMESTAMP NOT NULL,
    CHECK (expiry_date > mfg_date)
);

CREATE TABLE orders (
    order_id     SERIAL PRIMARY KEY,
    store_id     INT NOT NULL REFERENCES dark_stores(store_id),
    order_time   TIMESTAMP NOT NULL,
    status       VARCHAR(20) NOT NULL CHECK (status IN ('DELIVERED','CANCELLED','OUT_FOR_DELIVERY','PACKED')),
    delivery_minutes INT,
    total_amount NUMERIC(10,2) NOT NULL
);

CREATE TABLE order_items (
    order_item_id SERIAL PRIMARY KEY,
    order_id      INT NOT NULL REFERENCES orders(order_id),
    product_id    INT NOT NULL REFERENCES products(product_id),
    quantity      INT NOT NULL CHECK (quantity > 0),
    unit_price    NUMERIC(10,2) NOT NULL
);

CREATE TABLE inventory_minute_snapshots (   -- per-minute stock tracking
    snapshot_id   BIGSERIAL PRIMARY KEY,
    store_id      INT NOT NULL REFERENCES dark_stores(store_id),
    product_id    INT NOT NULL REFERENCES products(product_id),
    snapshot_time TIMESTAMP NOT NULL,
    qty_available INT NOT NULL,
    units_sold_last_minute INT NOT NULL DEFAULT 0
);

CREATE INDEX idx_orders_time        ON orders(order_time);
CREATE INDEX idx_items_product      ON order_items(product_id);
CREATE INDEX idx_batches_expiry     ON inventory_batches(expiry_date);
CREATE INDEX idx_snap_store_time    ON inventory_minute_snapshots(store_id, snapshot_time);

-- ---------- Handy views for the store manager ----------
CREATE VIEW v_live_stock AS
SELECT s.store_name, p.product_name, p.category, i.qty_available, i.reorder_level,
       CASE WHEN i.qty_available <= i.reorder_level THEN 'REORDER' ELSE 'OK' END AS stock_status
FROM store_inventory i
JOIN dark_stores s ON s.store_id = i.store_id
JOIN products p    ON p.product_id = i.product_id;

CREATE VIEW v_daily_product_sales AS
SELECT o.store_id, DATE(o.order_time) AS sales_date, oi.product_id, p.product_name,
       SUM(oi.quantity) AS units_sold, SUM(oi.quantity*oi.unit_price) AS revenue
FROM orders o
JOIN order_items oi ON oi.order_id = o.order_id
JOIN products p     ON p.product_id = oi.product_id
WHERE o.status <> 'CANCELLED'
GROUP BY o.store_id, DATE(o.order_time), oi.product_id, p.product_name;

CREATE VIEW v_sales_per_minute AS
SELECT o.store_id, date_trunc('minute', o.order_time) AS minute_bucket,
       COUNT(DISTINCT o.order_id) AS orders, SUM(oi.quantity) AS units
FROM orders o JOIN order_items oi ON oi.order_id = o.order_id
GROUP BY o.store_id, date_trunc('minute', o.order_time);

CREATE VIEW v_expiring_soon AS
SELECT s.store_name, p.product_name, b.batch_no, b.remaining_qty, b.expiry_date,
       (b.expiry_date - CURRENT_DATE) AS days_left
FROM inventory_batches b
JOIN dark_stores s ON s.store_id = b.store_id
JOIN products p    ON p.product_id = b.product_id
WHERE b.remaining_qty > 0 AND b.expiry_date <= CURRENT_DATE + 3
ORDER BY b.expiry_date;