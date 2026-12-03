from pathlib import Path

import psycopg


from config import database_url

ORDER_SELECT = """
SELECT o.id, o.customer_id AS "customerId", c.name AS "customerName",
       c.phone AS "customerPhone", o.item_name AS "itemName", o.amount,
       o.delivery_code AS "deliveryCode", o.status,
       o.estimated_delivery_days AS "estimatedDeliveryDays",
       o.estimated_delivery AS "estimatedDelivery",
       (o.status <> 'delivered' AND o.estimated_delivery < CURRENT_DATE) AS "isOverdue",
       o.created_at AS "createdAt", o.updated_at AS "updatedAt"
FROM orders o
JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
"""


def apply_migrations() -> None:
    migration_paths = sorted((Path(__file__).parent / "migrations").glob("*.sql"))
    with connect(database_url()) as connection:
        with connection.transaction():
            connection.execute("SELECT pg_advisory_xact_lock(360001)")
            for migration_path in migration_paths:
                migration = migration_path.read_text(encoding="utf-8")
                connection.execute(migration)
                print(f"Applied {migration_path.name}")


def connect(url: str, **kwargs):
    return psycopg.connect(url, **kwargs)
