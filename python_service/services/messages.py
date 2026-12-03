import secrets
from typing import Any

from fastapi import HTTPException
from psycopg.rows import dict_row


from config import database_url
from db import connect
from validation import validate_uuid, text_value
from utils.phone import normalize_tr_mobile

async def simulate_messages(body: dict[str, Any], user_id: str):
    raw_ids = body.get("customerIds")
    message = text_value(body.get("message"), "Mesaj", 1000, required=True)
    if any(ord(char) < 32 and char not in "\t\n" for char in message):
        raise HTTPException(status_code=400, detail="Mesaj geçersiz karakterler içeremez.")
    if body.get("consentConfirmed") is not True:
        raise HTTPException(status_code=400, detail="SMS göndermeden önce alıcı izinlerini doğrulayın.")
    if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > 500:
        raise HTTPException(status_code=400, detail="1 ile 500 arasında geçerli müşteri seçin.")
    customer_ids = list(dict.fromkeys(validate_uuid(value, "Geçersiz müşteri numarası.") for value in raw_ids))
    with connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(
            "SELECT id, phone FROM customers WHERE user_id = %s AND id = ANY(%s::uuid[])",
            (user_id, customer_ids),
        ).fetchall()
    if len(rows) != len(customer_ids):
        raise HTTPException(status_code=404, detail="Seçilen müşteriler bulunamadı.")
    for row in rows:
        if normalize_tr_mobile(row["phone"]) is None:
            raise HTTPException(
                status_code=400,
                detail="Seçilen müşterilerden birinin telefonu geçersiz. Türkiye cep numaralarını 05xx xxx xx xx biçiminde kontrol edin.",
            )
    return {
        "sent": len(customer_ids),
        "simulation": True,
        "jobId": f"DEMO-{secrets.randbelow(900000) + 100000}",
        "message": "Demo modunda simüle edildi; gerçek SMS gönderilmedi.",
    }
