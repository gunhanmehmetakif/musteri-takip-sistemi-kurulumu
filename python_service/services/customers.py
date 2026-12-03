from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row


from config import database_url
from db import connect
from validation import validate_uuid, text_value, decimal_value, normalize_customer, customer_json, transaction_json, clamp_page

def list_customers(user_id: str):
    with connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(
            """SELECT id, name, email, phone, company, total_purchase, created_at
               FROM customers WHERE user_id = %s
               ORDER BY total_purchase DESC, created_at DESC""",
            (user_id,),
        ).fetchall()
    return {"customers": [customer_json(row) for row in rows]}


async def create_customer(body: dict[str, Any], user_id: str):
    customer = normalize_customer(body)
    try:
        with connect(database_url(), row_factory=dict_row) as connection:
            row = connection.execute(
                """INSERT INTO customers (user_id, name, email, phone, company, total_purchase)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (user_id, lower(email)) WHERE email IS NOT NULL AND email <> ''
                   DO NOTHING
                   RETURNING id, name, email, phone, company, total_purchase, created_at""",
                (user_id, customer["name"], customer["email"], customer["phone"],
                 customer["company"], customer["totalPurchase"]),
            ).fetchone()
    except UniqueViolation as error:
        raise HTTPException(status_code=409, detail="Bu e-posta adresi listenizde zaten kayıtlı.") from error
    if not row:
        raise HTTPException(status_code=409, detail="Bu e-posta adresi listenizde zaten kayıtlı.")
    return {"customer": customer_json(row)}


async def import_customers(body: dict[str, Any], user_id: str):
    raw_customers = body.get("customers")
    if not isinstance(raw_customers, list) or not raw_customers:
        raise HTTPException(status_code=400, detail="Aktarılacak müşteri listesi boş.")
    if len(raw_customers) > 500:
        raise HTTPException(status_code=400, detail="Tek seferde en fazla 500 müşteri aktarabilirsiniz.")
    customers = [normalize_customer(customer) for customer in raw_customers]
    imported = []
    with connect(database_url(), row_factory=dict_row) as connection:
        with connection.transaction():
            for customer in customers:
                row = connection.execute(
                    """INSERT INTO customers (user_id, name, email, phone, company, total_purchase)
                       VALUES (%s, %s, %s, %s, %s, %s)
                       ON CONFLICT (user_id, lower(email)) WHERE email IS NOT NULL AND email <> ''
                       DO NOTHING
                       RETURNING id, name, email, phone, company, total_purchase, created_at""",
                    (user_id, customer["name"], customer["email"], customer["phone"],
                     customer["company"], customer["totalPurchase"]),
                ).fetchone()
                if row:
                    imported.append(customer_json(row))
    return {"customers": imported, "imported": len(imported), "skipped": len(customers) - len(imported)}


async def update_customer(customer_id: str, body: dict[str, Any], user_id: str):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    customer = normalize_customer(body)
    try:
        with connect(database_url(), row_factory=dict_row) as connection:
            row = connection.execute(
                """UPDATE customers
                   SET name = %s, email = %s, phone = %s, company = %s, total_purchase = %s
                   WHERE id = %s AND user_id = %s
                   RETURNING id, name, email, phone, company, total_purchase, created_at""",
                (customer["name"], customer["email"], customer["phone"], customer["company"],
                 customer["totalPurchase"], customer_id, user_id),
            ).fetchone()
    except UniqueViolation as error:
        raise HTTPException(status_code=409, detail="Bu e-posta adresi başka bir müşterinizde zaten kayıtlı.") from error
    if not row:
        raise HTTPException(status_code=404, detail="Müşteri bulunamadı.")
    return {"customer": customer_json(row)}


def delete_customer(customer_id: str, user_id: str):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    with connect(database_url()) as connection:
        result = connection.execute(
            "DELETE FROM customers WHERE id = %s AND user_id = %s",
            (customer_id, user_id),
        )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Müşteri bulunamadı.")
    return {"deleted": True}


def list_transactions(customer_id: str, user_id: str):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    with connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(
            """SELECT id, customer_id, type, item_name, amount, note, created_at
               FROM customer_transactions
               WHERE user_id = %s AND customer_id = %s
               ORDER BY created_at DESC LIMIT 100""",
            (user_id, customer_id),
        ).fetchall()
    return {"transactions": [transaction_json(row) for row in rows]}


async def create_transaction(customer_id: str, body: dict[str, Any], user_id: str):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    transaction_type = body.get("type")
    if not isinstance(transaction_type, str) or transaction_type not in {"purchase", "return", "exchange"}:
        raise HTTPException(status_code=400, detail='İşlem türü "purchase", "return" veya "exchange" olmalıdır.')
    item_name = text_value(body.get("itemName"), "Ürün veya işlem açıklaması", 200, required=True)
    amount = decimal_value(body.get("amount", 0), "Tutar", Decimal("1000000000"))
    note = text_value(body.get("note"), "Not", 500)
    with connect(database_url(), row_factory=dict_row) as connection:
        with connection.transaction():
            customer = connection.execute(
                """SELECT id, total_purchase FROM customers
                   WHERE id = %s AND user_id = %s FOR UPDATE""",
                (customer_id, user_id),
            ).fetchone()
            if not customer:
                raise HTTPException(status_code=404, detail="Müşteri bulunamadı.")
            current_total = Decimal(customer["total_purchase"])
            if transaction_type == "purchase":
                next_total = current_total + amount
            elif transaction_type == "return":
                next_total = max(Decimal(0), current_total - amount)
            else:
                next_total = max(Decimal(0), current_total + amount)
            transaction = connection.execute(
                """INSERT INTO customer_transactions (user_id, customer_id, type, item_name, amount, note)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   RETURNING id, customer_id, type, item_name, amount, note, created_at""",
                (user_id, customer_id, transaction_type, item_name, amount, note or None),
            ).fetchone()
            updated_customer = connection.execute(
                """UPDATE customers SET total_purchase = %s
                   WHERE id = %s AND user_id = %s
                   RETURNING id, name, email, phone, company, total_purchase, created_at""",
                (next_total, customer_id, user_id),
            ).fetchone()
    return {"transaction": transaction_json(transaction), "customer": customer_json(updated_customer)}

def get_customers_page_data(user_id: str, search: str, customer_filter: str, sort: str, direction: str, raw_page: str = "1") -> dict[str, Any]:
    sort_columns = {"created": "created_at", "name": "lower(name)", "value": "total_purchase"}
    if sort not in sort_columns:
        sort = "created"
    if direction not in {"asc", "desc"}:
        direction = "desc"
    where = ["user_id = %s"]
    parameters: list[Any] = [user_id]
    if search:
        where.append("(name ILIKE %s OR email ILIKE %s OR phone ILIKE %s OR company ILIKE %s)")
        search_pattern = f"%{search}%"
        parameters.extend([search_pattern] * 4)
    if customer_filter == "vip":
        where.append("total_purchase >= 10000")
    elif customer_filter == "new":
        where.append("created_at >= now() - interval '30 days'")
    query = " AND ".join(where)
    with connect(database_url(), row_factory=dict_row) as connection:
        filtered_count = connection.execute(
            f"SELECT count(*) AS total FROM customers WHERE {query}",
            parameters,
        ).fetchone()["total"]
        page, page_count = clamp_page(raw_page, filtered_count)
        customers = connection.execute(
            f"""SELECT id, name, email, phone, company, total_purchase, created_at
                FROM customers WHERE {query}
                ORDER BY {sort_columns[sort]} {direction.upper()}, created_at DESC
                LIMIT %s OFFSET %s""",
            (*parameters, 50, (page - 1) * 50),
        ).fetchall()
        stats = connection.execute(
            """SELECT count(*) AS total,
                      COALESCE(sum(total_purchase), 0) AS value,
                      count(*) FILTER (
                        WHERE regexp_replace(phone, '[^0-9]', '', 'g') ~ '^(0090|90)?0?5[0-9]{9}$'
                      ) AS sms_count
               FROM customers WHERE user_id = %s""",
            (user_id,),
        ).fetchone()
    rows = [customer_json(row) for row in customers]
    return {"customers": rows, "stats": stats, "sort": sort, "direction": direction, "filtered_count": filtered_count, "page": page, "page_count": page_count}


def get_customer_detail_data(user_id: str, customer_id: str) -> dict[str, Any]:
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    with connect(database_url(), row_factory=dict_row) as connection:
        customer = connection.execute(
            """SELECT id, name, email, phone, company, total_purchase, created_at
               FROM customers WHERE id = %s AND user_id = %s""",
            (customer_id, user_id),
        ).fetchone()
        if not customer:
            raise HTTPException(status_code=404, detail="Müşteri bulunamadı.")
        transactions = connection.execute(
            """SELECT id, customer_id, type, item_name, amount, note, created_at
               FROM customer_transactions
               WHERE customer_id = %s AND user_id = %s
               ORDER BY created_at DESC LIMIT 100""",
            (customer_id, user_id),
        ).fetchall()
    return {"customer": customer_json(customer), "transactions": [transaction_json(row) for row in transactions]}


