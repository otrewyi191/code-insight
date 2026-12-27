CREATE TABLE orders (
    request_id VARCHAR(40) PRIMARY KEY,
    sku VARCHAR(20) NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    status VARCHAR(16) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_orders_pending ON orders (status, created_at);

CREATE TABLE quotes (
    request_id VARCHAR(40) PRIMARY KEY REFERENCES orders(request_id),
    cents INTEGER NOT NULL CHECK (cents > 0)
);
