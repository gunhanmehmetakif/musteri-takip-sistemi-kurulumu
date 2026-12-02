CREATE TABLE IF NOT EXISTS order_delivery_alerts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
  order_id uuid NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  estimated_delivery date NOT NULL,
  message text NOT NULL,
  channel varchar(20) NOT NULL DEFAULT 'demo',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (order_id, estimated_delivery)
);

CREATE INDEX IF NOT EXISTS orders_user_estimated_delivery_idx
  ON orders(user_id, estimated_delivery)
  WHERE status <> 'delivered' AND estimated_delivery IS NOT NULL;

CREATE INDEX IF NOT EXISTS order_delivery_alerts_user_created_idx
  ON order_delivery_alerts(user_id, created_at DESC);
