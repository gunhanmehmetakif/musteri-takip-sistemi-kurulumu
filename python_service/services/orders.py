from decimal import Decimal
from typing import Any
from urllib.parse import quote

import psycopg
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row


from config import ORDER_STATUSES, NOTIFICATION_MESSAGES, database_url
from db import ORDER_SELECT, connect
from validation import validate_uuid, text_value, decimal_value, order_json, clamp_page
from utils.phone import normalize_tr_mobile

def get_order(connection: psycopg.Connection, user_id: str, order_id: str) -> dict[str, Any] | None:
    return connection.execute(
        ORDER_SELECT + " WHERE o.id = %s AND o.user_id = %s",
        (order_id, user_id),
    ).fetchone()


def list_orders(user_id: str):
    with connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(ORDER_SELECT + " WHERE o.user_id = %s ORDER BY o.created_at DESC", (user_id,)).fetchall()
    return {"orders": [order_json(row) for row in rows]}


async def create_order(body: dict[str, Any], user_id: str):
    customer_id = validate_uuid(body.get("customerId"), "Lütfen geçerli bir müşteri seçin.")
    item_name = text_value(body.get("itemName"), "Sipariş açıklaması", 200, required=True)
    amount = decimal_value(body.get("amount"), "Sipariş tutarı", Decimal("9999999999.99"))
    delivery_code = text_value(body.get("deliveryCode"), "Teslimat kodu", 80) or "*****"
    raw_days = body.get("estimatedDeliveryDays")
    if raw_days in (None, ""):
        estimated_days = None
    elif isinstance(raw_days, bool) or not isinstance(raw_days, int) or not 0 <= raw_days <= 365:
        raise HTTPException(status_code=400, detail="Tahmini teslim süresi 0 ile 365 gün arasında tam sayı olmalıdır.")
    else:
        estimated_days = raw_days
    with connect(database_url(), row_factory=dict_row) as connection:
        with connection.transaction():
            customer = connection.execute(
                "SELECT id FROM customers WHERE id = %s AND user_id = %s",
                (customer_id, user_id),
            ).fetchone()
            if not customer:
                raise HTTPException(status_code=404, detail="Seçilen müşteri bulunamadı.")
            inserted = connection.execute(
                """INSERT INTO orders
                     (user_id, customer_id, item_name, amount, delivery_code,
                      estimated_delivery_days, estimated_delivery)
                   VALUES (%s, %s, %s, %s, %s, %s,
                     CASE WHEN %s::integer IS NULL THEN NULL ELSE CURRENT_DATE + %s::integer END)
                   RETURNING id""",
                (user_id, customer_id, item_name, amount, delivery_code,
                 estimated_days, estimated_days, estimated_days),
            ).fetchone()
            row = get_order(connection, user_id, str(inserted["id"]))
    return JSONResponse(status_code=201, content=jsonable_encoder({"order": order_json(row)}))


async def update_order(order_id: str, body: dict[str, Any], user_id: str):
    order_id = validate_uuid(order_id, "Geçersiz sipariş numarası.")
    status = body.get("status")
    if not isinstance(status, str) or status not in ORDER_STATUSES:
        raise HTTPException(status_code=400, detail="Geçerli bir sipariş durumu seçin.")
    if "deliveryCode" in body and not isinstance(body["deliveryCode"], str):
        raise HTTPException(status_code=400, detail="Teslimat kodu metin biçiminde olmalıdır.")
    delivery_code = text_value(body.get("deliveryCode"), "Teslimat kodu", 80) if "deliveryCode" in body else None
    if delivery_code == "":
        delivery_code = None
    notification = None
    with connect(database_url(), row_factory=dict_row) as connection:
        with connection.transaction():
            previous = connection.execute(
                """SELECT o.status, o.delivery_code, c.name AS customer_name
                   FROM orders o
                   JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
                   WHERE o.id = %s AND o.user_id = %s
                   FOR UPDATE OF o""",
                (order_id, user_id),
            ).fetchone()
            if not previous:
                raise HTTPException(status_code=404, detail="Sipariş bulunamadı.")
            status_changed = previous["status"] != status
            connection.execute(
                """UPDATE orders SET status = %s,
                     delivery_code = COALESCE(%s, delivery_code),
                     updated_at = now()
                   WHERE id = %s AND user_id = %s""",
                (status, delivery_code, order_id, user_id),
            )
            if status_changed:
                message = f"Sayın {previous['customer_name']}, {NOTIFICATION_MESSAGES[status]}"
                if status == "shipped":
                    message = (
                        f"Sayın {previous['customer_name']}, siparişiniz kargoya verilmiştir. "
                        f"Siparişinizi {delivery_code or previous['delivery_code'] or '*****'} kodu ile gün içinde teslim alabilirsiniz."
                    )
                connection.execute(
                    """INSERT INTO order_status_notifications
                         (user_id, order_id, previous_status, new_status, message, channel)
                       VALUES (%s, %s, %s, %s, %s, 'demo')""",
                    (user_id, order_id, previous["status"], status, message),
                )
                notification = {"logged": True, "simulation": True}
            row = get_order(connection, user_id, order_id)
    return {"order": order_json(row), "notification": notification}

def get_orders_page_data(user_id: str, raw_page: str = "1") -> dict[str, Any]:
    with connect(database_url(), row_factory=dict_row) as connection:
        customer_rows = connection.execute(
            "SELECT id, name FROM customers WHERE user_id = %s ORDER BY name",
            (user_id,),
        ).fetchall()
        filtered_count = connection.execute(
            "SELECT count(*) AS total FROM orders WHERE user_id = %s",
            (user_id,),
        ).fetchone()["total"]
        page, page_count = clamp_page(raw_page, filtered_count)
        order_rows = connection.execute(
            ORDER_SELECT + " WHERE o.user_id = %s ORDER BY o.created_at DESC LIMIT %s OFFSET %s",
            (user_id, 50, (page - 1) * 50),
        ).fetchall()
    orders = []
    for row in order_rows:
        order = order_json(row)
        order["overdue"] = row["isOverdue"]
        order["message"] = f"Sayın {order['customerName']}, {NOTIFICATION_MESSAGES.get(order['status'], 'Siparişiniz güncellendi.')}"
        digits = normalize_tr_mobile(order.get("customerPhone"))
        if digits:
            order["sms_url"] = f"sms:0{digits}?body={quote(order['message'])}"
            order["whatsapp_url"] = f"https://wa.me/90{digits}?text={quote(order['message'])}"
        else:
            order["sms_url"] = ""
            order["whatsapp_url"] = ""
        orders.append(order)
    return {
        "orders": orders,
        "filtered_count": filtered_count,
        "page": page,
        "page_count": page_count,
        "customers": [{"id": str(row["id"]), "name": row["name"]} for row in customer_rows],
    }


