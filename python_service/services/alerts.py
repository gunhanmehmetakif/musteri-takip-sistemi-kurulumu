from typing import Any

from psycopg.rows import dict_row


from config import DELAY_APOLOGY, DELAY_PROMISE, database_url
from db import connect

def create_delivery_alerts() -> dict[str, Any]:
    with connect(database_url(), row_factory=dict_row) as connection:
        created = connection.execute(
            """INSERT INTO order_delivery_alerts
                 (user_id, order_id, estimated_delivery, message, channel)
               SELECT o.user_id, o.id, o.estimated_delivery,
                      'Sayın ' || c.name || ', siparişinizin tahmini teslim tarihi geçmiştir. '
                      || %s || ' ' || %s,
                      'demo'
               FROM orders o
               JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
               WHERE o.status <> 'delivered'
                 AND o.estimated_delivery < CURRENT_DATE
               ON CONFLICT (order_id, estimated_delivery) DO NOTHING
               RETURNING id""",
            (DELAY_APOLOGY, DELAY_PROMISE),
        ).fetchall()
        expired_sessions = connection.execute(
            "DELETE FROM python_auth_sessions WHERE expires_at < now()"
        ).rowcount
        auth_attempts = connection.execute(
            "DELETE FROM python_auth_attempts WHERE window_started_at < now() - interval '1 day'"
        ).rowcount
    return {
        "created": len(created),
        "simulation": True,
        "expiredSessionsDeleted": expired_sessions,
        "authAttemptsDeleted": auth_attempts,
    }

def delivery_delay_message(customer_name: str) -> str:
    return (
        f"Sayın {customer_name}, siparişinizin tahmini teslim tarihi geçmiştir. "
        f"{DELAY_APOLOGY} {DELAY_PROMISE}"
    )
