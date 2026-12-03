import re
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from fastapi import HTTPException


from config import UUID_PATTERN

def validate_uuid(value: Any, message: str) -> str:
    if not isinstance(value, str) or not UUID_PATTERN.fullmatch(value):
        raise HTTPException(status_code=400, detail=message)
    return str(UUID(value))


def text_value(value: Any, field: str, maximum: int, required: bool = False) -> str:
    result = value.strip() if isinstance(value, str) else ""
    if required and not result:
        raise HTTPException(status_code=400, detail=f"{field} zorunludur.")
    if len(result) > maximum:
        raise HTTPException(status_code=400, detail=f"{field} {maximum} karakteri aşamaz.")
    return result


def decimal_value(value: Any, field: str, maximum: Decimal) -> Decimal:
    if isinstance(value, bool):
        raise HTTPException(status_code=400, detail=f"{field} geçerli olmalıdır.")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise HTTPException(status_code=400, detail=f"{field} geçerli olmalıdır.") from error
    if not parsed.is_finite() or parsed < 0 or parsed > maximum:
        raise HTTPException(status_code=400, detail=f"{field} geçerli bir sayı olmalıdır.")
    return parsed


def normalize_customer(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail="Geçersiz müşteri bilgisi.")
    name = text_value(value.get("name"), "Ad soyad", 120, required=True)
    email = text_value(value.get("email"), "E-posta", 254).lower()
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(status_code=400, detail="Geçerli bir e-posta adresi girin.")
    phone = text_value(value.get("phone"), "Telefon", 40)
    company = text_value(value.get("company"), "Şirket", 160)
    total_purchase = decimal_value(value.get("totalPurchase", 0), "Alışveriş tutarı", Decimal("1000000000"))
    return {
        "name": name,
        "email": email or None,
        "phone": phone or None,
        "company": company or None,
        "totalPurchase": total_purchase,
    }


def customer_json(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "email": row["email"],
        "phone": row["phone"],
        "company": row["company"],
        "totalPurchase": float(row["total_purchase"]),
        "createdAt": row["created_at"].isoformat(),
    }


def transaction_json(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "customerId": str(row["customer_id"]),
        "type": row["type"],
        "itemName": row["item_name"],
        "amount": float(row["amount"]),
        "note": row["note"],
        "createdAt": row["created_at"].isoformat(),
    }


def order_json(row: dict[str, Any]) -> dict[str, Any]:
    estimated_delivery = row["estimatedDelivery"]
    return {
        "id": str(row["id"]),
        "customerId": str(row["customerId"]),
        "customerName": row["customerName"],
        "customerPhone": row["customerPhone"],
        "itemName": row["itemName"],
        "amount": float(row["amount"]),
        "deliveryCode": row["deliveryCode"],
        "status": row["status"],
        "estimatedDeliveryDays": row["estimatedDeliveryDays"],
        "estimatedDelivery": estimated_delivery.isoformat() if estimated_delivery else None,
        "createdAt": row["createdAt"].isoformat(),
        "updatedAt": row["updatedAt"].isoformat(),
    }


def normalize_email(value: Any) -> str:
    email = value.strip().lower() if isinstance(value, str) else ""
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(status_code=400, detail="Geçerli bir e-posta adresi girin.")
    return email


def clamp_page(raw_page: str, total: int, page_size: int = 50) -> tuple[int, int]:
    try:
        page = max(1, int(raw_page))
    except (TypeError, ValueError):
        page = 1
    page_count = max(1, (total + page_size - 1) // page_size)
    return min(page, page_count), page_count
