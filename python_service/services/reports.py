
from psycopg.rows import dict_row


from config import ORDER_STATUSES, database_url
from db import connect

def get_reports(user_id: str):
    with connect(database_url(), row_factory=dict_row) as connection:
        overview = connection.execute(
            """SELECT
                 (SELECT count(*) FROM customers WHERE user_id = %s) AS customer_count,
                 count(*) AS order_count,
                 COALESCE(sum(amount), 0) AS order_value,
                 COALESCE(avg(amount), 0) AS average_order_value,
                 count(*) FILTER (
                   WHERE status <> 'delivered'
                     AND estimated_delivery < CURRENT_DATE
                 ) AS overdue_count,
                 count(*) FILTER (WHERE status = 'delivered') AS delivered_count
               FROM orders WHERE user_id = %s""",
            (user_id, user_id),
        ).fetchone()
        monthly_sales = connection.execute(
            """SELECT to_char(month_start, 'YYYY-MM') AS month,
                      COALESCE(sum(o.amount), 0) AS order_value,
                      count(o.id) AS order_count
               FROM generate_series(
                 date_trunc('month', CURRENT_DATE) - interval '11 months',
                 date_trunc('month', CURRENT_DATE),
                 interval '1 month'
               ) AS months(month_start)
               LEFT JOIN orders o
                 ON o.user_id = %s
                AND o.created_at >= month_start
                AND o.created_at < month_start + interval '1 month'
               GROUP BY month_start
               ORDER BY month_start""",
            (user_id,),
        ).fetchall()
        statuses = connection.execute(
            """SELECT status, count(*) AS order_count
               FROM orders WHERE user_id = %s GROUP BY status""",
            (user_id,),
        ).fetchall()
        segments = connection.execute(
            """WITH order_activity AS (
                 SELECT customer_id, user_id, count(*) AS order_count, max(created_at) AS last_order_at
                 FROM orders WHERE user_id = %s GROUP BY customer_id, user_id
               ), transaction_activity AS (
                 SELECT customer_id, user_id, count(*) AS transaction_count, max(created_at) AS last_transaction_at
                 FROM customer_transactions WHERE user_id = %s GROUP BY customer_id, user_id
               ), customer_segments AS (
                 SELECT c.id, c.name, c.total_purchase,
                        COALESCE(oa.order_count, 0) + COALESCE(ta.transaction_count, 0) AS activity_count,
                        GREATEST(
                          c.created_at,
                          COALESCE(oa.last_order_at, c.created_at),
                          COALESCE(ta.last_transaction_at, c.created_at)
                        ) AS last_activity,
                        CASE
                          WHEN c.total_purchase >= 10000
                               AND (COALESCE(oa.order_count, 0) + COALESCE(ta.transaction_count, 0)) > 0
                               AND GREATEST(
                                 COALESCE(oa.last_order_at, c.created_at),
                                 COALESCE(ta.last_transaction_at, c.created_at)
                               ) >= now() - interval '90 days' THEN 'vip'
                          WHEN (COALESCE(oa.order_count, 0) + COALESCE(ta.transaction_count, 0)) > 0
                               AND GREATEST(
                                 COALESCE(oa.last_order_at, c.created_at),
                                 COALESCE(ta.last_transaction_at, c.created_at)
                               ) < now() - interval '90 days' THEN 'at_risk'
                          WHEN (COALESCE(oa.order_count, 0) + COALESCE(ta.transaction_count, 0)) > 0 THEN 'active'
                          ELSE 'new'
                        END AS segment
                 FROM customers c
                 LEFT JOIN order_activity oa ON oa.customer_id = c.id AND oa.user_id = c.user_id
                 LEFT JOIN transaction_activity ta ON ta.customer_id = c.id AND ta.user_id = c.user_id
                 WHERE c.user_id = %s
               )
               SELECT id, name, total_purchase, activity_count, last_activity, segment
               FROM customer_segments
               ORDER BY total_purchase DESC, activity_count DESC, name
               LIMIT 10""",
            (user_id, user_id, user_id),
        ).fetchall()
        segment_counts = connection.execute(
            """WITH activity AS (
                 SELECT c.id, c.total_purchase,
                        COALESCE(oa.activity_count, 0) + COALESCE(ta.activity_count, 0) AS activity_count,
                        GREATEST(
                          COALESCE(oa.last_activity, c.created_at),
                          COALESCE(ta.last_activity, c.created_at)
                        ) AS last_activity
                 FROM customers c
                 LEFT JOIN (
                   SELECT customer_id, user_id, count(*) AS activity_count, max(created_at) AS last_activity
                   FROM orders WHERE user_id = %s GROUP BY customer_id, user_id
                 ) oa ON oa.customer_id = c.id AND oa.user_id = c.user_id
                 LEFT JOIN (
                   SELECT customer_id, user_id, count(*) AS activity_count, max(created_at) AS last_activity
                   FROM customer_transactions WHERE user_id = %s GROUP BY customer_id, user_id
                 ) ta ON ta.customer_id = c.id AND ta.user_id = c.user_id
                 WHERE c.user_id = %s
               )
               SELECT CASE
                        WHEN total_purchase >= 10000
                             AND activity_count > 0
                             AND last_activity >= now() - interval '90 days' THEN 'vip'
                        WHEN (activity_count > 0) AND last_activity < now() - interval '90 days' THEN 'at_risk'
                        WHEN activity_count > 0 THEN 'active'
                        ELSE 'new'
                      END AS segment,
                      count(*) AS customer_count
               FROM activity GROUP BY segment""",
            (user_id, user_id, user_id),
        ).fetchall()
        delivery_alerts = connection.execute(
            """SELECT a.id, a.message, a.estimated_delivery AS "estimatedDelivery",
                      a.created_at AS "createdAt", c.name AS "customerName", o.item_name AS "itemName"
               FROM order_delivery_alerts a
               JOIN orders o ON o.id = a.order_id AND o.user_id = a.user_id
               JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
               WHERE a.user_id = %s
               ORDER BY a.created_at DESC
               LIMIT 10""",
            (user_id,),
        ).fetchall()

    status_counts = {status: 0 for status in ORDER_STATUSES}
    for row in statuses:
        status_counts[row["status"]] = row["order_count"]
    segment_totals = {"vip": 0, "active": 0, "at_risk": 0, "new": 0}
    for row in segment_counts:
        segment_totals[row["segment"]] = row["customer_count"]

    order_count = overview["order_count"]
    delivered_count = overview["delivered_count"]
    return {
        "overview": {
            "customerCount": overview["customer_count"],
            "orderCount": order_count,
            "orderValue": float(overview["order_value"]),
            "averageOrderValue": float(overview["average_order_value"]),
            "overdueCount": overview["overdue_count"],
            "deliveryRate": round(delivered_count / order_count * 100, 1) if order_count else 0,
        },
        "monthlySales": [
            {"month": row["month"], "orderValue": float(row["order_value"]), "orderCount": row["order_count"]}
            for row in monthly_sales
        ],
        "orderStatuses": status_counts,
        "customerSegments": segment_totals,
        "topCustomers": [
            {
                "id": str(row["id"]),
                "name": row["name"],
                "totalPurchase": float(row["total_purchase"]),
                "activityCount": row["activity_count"],
                "lastActivity": row["last_activity"].isoformat(),
                "segment": row["segment"],
            }
            for row in segments
        ],
        "deliveryAlerts": [
            {
                "id": str(row["id"]),
                "customerName": row["customerName"],
                "itemName": row["itemName"],
                "message": row["message"],
                "estimatedDelivery": row["estimatedDelivery"].isoformat(),
                "createdAt": row["createdAt"].isoformat(),
            }
            for row in delivery_alerts
        ],
    }
