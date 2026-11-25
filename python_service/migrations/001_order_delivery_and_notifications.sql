CREATE TABLE IF NOT EXISTS customers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
  name varchar(120) NOT NULL,
  email varchar(254),
  phone varchar(40),
  company varchar(160),
  total_purchase numeric(12, 2) NOT NULL DEFAULT 0 CHECK (total_purchase >= 0),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS customers_user_email_unique
  ON customers(user_id, lower(email)) WHERE email IS NOT NULL AND email <> '';
CREATE INDEX IF NOT EXISTS customers_user_purchase_idx ON customers(user_id, total_purchase DESC);
CREATE INDEX IF NOT EXISTS customers_user_created_idx ON customers(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS orders (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
  customer_id uuid NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
  item_name varchar(200) NOT NULL,
  amount numeric(12, 2) NOT NULL CHECK (amount >= 0),
  delivery_code varchar(80) NOT NULL DEFAULT '*****',
  status varchar(32) NOT NULL DEFAULT 'order_received'
    CHECK (status IN ('order_received', 'preparing', 'shipped', 'delivered')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS orders_user_created_idx ON orders(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS customer_transactions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
  customer_id uuid NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
  type varchar(20) NOT NULL CHECK (type IN ('purchase', 'return', 'exchange')),
  item_name varchar(200) NOT NULL,
  amount numeric(12, 2) NOT NULL DEFAULT 0,
  note text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS customer_transactions_user_cust_idx
  ON customer_transactions(user_id, customer_id, created_at DESC);

ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS estimated_delivery_days integer;

ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS estimated_delivery date;

CREATE TABLE IF NOT EXISTS order_status_notifications (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
  order_id uuid NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  previous_status varchar(32) NOT NULL,
  new_status varchar(32) NOT NULL,
  message text NOT NULL,
  channel varchar(20) NOT NULL DEFAULT 'demo',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS order_status_notifications_user_order_idx
  ON order_status_notifications(user_id, order_id, created_at DESC);
