import csv
import io
import re
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse


from security import get_python_session, require_authenticated_user
from templating import render_page, redirect_with_flash, form_error_redirect
from validation import validate_uuid
from services import customers as customer_services, messages as message_services
from routers.auth import request_object

api_router = APIRouter()
pages_router = APIRouter()
forms_router = APIRouter()


def customer_form_values(form: Any) -> dict[str, Any]:
    return {
        "name": form.get("name", ""),
        "email": form.get("email", ""),
        "phone": form.get("phone", ""),
        "company": form.get("company", ""),
        "totalPurchase": form.get("totalPurchase", "0"),
    }


@api_router.get("/api/v1/customers")
@api_router.get("/api/customers")
def list_customers(user_id: str = Depends(require_authenticated_user)):
    return customer_services.list_customers(user_id)

@api_router.post("/api/v1/customers", status_code=201)
@api_router.post("/api/customers", status_code=201)
async def create_customer(request: Request, user_id: str = Depends(require_authenticated_user)):
    return await customer_services.create_customer(await request_object(request), user_id)

@api_router.post("/api/v1/customers/import")
@api_router.post("/api/customers/import")
async def import_customers(request: Request, user_id: str = Depends(require_authenticated_user)):
    return await customer_services.import_customers(await request_object(request), user_id)

@api_router.patch("/api/v1/customers/{customer_id}")
@api_router.patch("/api/customers/{customer_id}")
async def update_customer(customer_id: str, request: Request, user_id: str = Depends(require_authenticated_user)):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    return await customer_services.update_customer(customer_id, await request_object(request), user_id)

@api_router.delete("/api/v1/customers/{customer_id}")
@api_router.delete("/api/customers/{customer_id}")
def delete_customer(customer_id: str, user_id: str = Depends(require_authenticated_user)):
    return customer_services.delete_customer(customer_id, user_id)

@api_router.get("/api/v1/customers/{customer_id}/transactions")
@api_router.get("/api/customers/{customer_id}/transactions")
def list_transactions(customer_id: str, user_id: str = Depends(require_authenticated_user)):
    return customer_services.list_transactions(customer_id, user_id)

@api_router.post("/api/v1/customers/{customer_id}/transactions", status_code=201)
@api_router.post("/api/customers/{customer_id}/transactions", status_code=201)
async def create_transaction(customer_id: str, request: Request, user_id: str = Depends(require_authenticated_user)):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    return await customer_services.create_transaction(customer_id, await request_object(request), user_id)

@pages_router.get("/customers")
def customers_page(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    user_id = session["id"]
    search = request.query_params.get("q", "").strip()[:100]
    customer_filter = request.query_params.get("filter", "all")
    sort = request.query_params.get("sort", "created")
    direction = request.query_params.get("direction", "desc")
    page_data = customer_services.get_customers_page_data(
        user_id, search, customer_filter, sort, direction, request.query_params.get("page", "1")
    )
    rows = page_data["customers"]
    stats = page_data["stats"]
    sort = page_data["sort"]
    direction = page_data["direction"]
    query_params = {"q": search, "filter": customer_filter, "sort": sort, "direction": direction}
    page = page_data["page"]
    context = {
        "page": page,
        "page_count": page_data["page_count"],
        "filtered_count": page_data["filtered_count"],
        "page_start": (page - 1) * 50 + 1 if page_data["filtered_count"] else 0,
        "page_end": min(page * 50, page_data["filtered_count"]),
        "previous_url": "/customers?" + urlencode({**query_params, "page": page - 1}),
        "next_url": "/customers?" + urlencode({**query_params, "page": page + 1}),
        "user": session,
        "active": "customers",
        "customers": rows,
        "total_customers": stats["total"],
        "total_value": float(stats["value"]),
        "sms_count": stats["sms_count"],
        "search": search,
        "customer_filter": customer_filter,
        "sort": sort,
        "direction": direction,
        "notice": request.query_params.get("notice", ""),
        "error": request.query_params.get("error", ""),
    }
    return render_page(request, "customers.html", context)


@pages_router.get("/customers/{customer_id}")
def customer_detail_page(request: Request, customer_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    detail = customer_services.get_customer_detail_data(session["id"], customer_id)
    return render_page(
        request,
        "customer_detail.html",
        {
            "user": session,
            "active": "customers",
            "customer": detail["customer"],
            "transactions": detail["transactions"],
            "notice": request.query_params.get("notice", ""),
            "error": request.query_params.get("error", ""),
        },
    )


@forms_router.post("/customers/create")
async def customer_create_form(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    try:
        await customer_services.create_customer(customer_form_values(form), session["id"])
    except Exception as error:
        return form_error_redirect("/", error)
    return redirect_with_flash("/", notice="Müşteri kaydedildi.")


@forms_router.post("/customers/{customer_id}/update")
async def customer_update_form(request: Request, customer_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    try:
        await customer_services.update_customer(customer_id, customer_form_values(form), session["id"])
    except Exception as error:
        return form_error_redirect(f"/customers/{quote(customer_id)}", error)
    return redirect_with_flash(f"/customers/{quote(customer_id)}", notice="Müşteri bilgileri güncellendi.")


@forms_router.post("/customers/{customer_id}/delete")
async def customer_delete_form(request: Request, customer_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    if form.get("confirmDelete") != "on":
        return redirect_with_flash(f"/customers/{quote(customer_id)}", error="Silmek için onay kutusunu işaretleyin.")
    try:
        customer_services.delete_customer(customer_id, session["id"])
    except Exception as error:
        return form_error_redirect(f"/customers/{quote(customer_id)}", error)
    return redirect_with_flash("/", notice="Müşteri silindi.")


@forms_router.post("/customers/{customer_id}/transactions/create")
async def transaction_create_form(request: Request, customer_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    body = {
        "type": form.get("type"),
        "itemName": form.get("itemName"),
        "amount": form.get("amount"),
        "note": form.get("note", ""),
    }
    try:
        await customer_services.create_transaction(
            customer_id,
            body,
            session["id"],
        )
    except Exception as error:
        return form_error_redirect(f"/customers/{quote(customer_id)}", error)
    return redirect_with_flash(f"/customers/{quote(customer_id)}", notice="İşlem kaydedildi.")


@forms_router.post("/customers/import")
async def customer_import_form(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    upload = form.get("file")
    if not upload or not hasattr(upload, "read"):
        return redirect_with_flash("/", error="İçe aktarılacak CSV dosyasını seçin.")
    content = await upload.read(2_000_001)
    if len(content) > 2_000_000:
        return redirect_with_flash("/", error="CSV dosyası en fazla 2 MB olabilir.")
    try:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            # Excel on Turkish Windows saves CSV as Windows-1254.
            text = content.decode("cp1254")
        header_line = text.split("\n", 1)[0]
        delimiter = ";" if header_line.count(";") > header_line.count(",") else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        if not reader.fieldnames:
            raise HTTPException(status_code=400, detail="CSV dosyasında sütun başlıkları bulunamadı.")
        normalized_headers = {
            re.sub(r"[\s_-]+", "", header.strip().lower()): header
            for header in reader.fieldnames
            if header
        }
        aliases = {
            "name": ("name", "ad", "adsoyad", "müşteri", "customer"),
            "email": ("email", "eposta", "e-posta"),
            "phone": ("phone", "telefon", "tel"),
            "company": ("company", "şirket", "sirket", "firma"),
            "totalPurchase": ("totalpurchase", "toplamalışveriş", "toplamharcama", "purchase"),
        }
        columns = {
            key: next((normalized_headers[name] for name in names if name in normalized_headers), None)
            for key, names in aliases.items()
        }
        if not columns["name"]:
            raise HTTPException(status_code=400, detail="CSV dosyasında ad veya name sütunu bulunmalıdır.")
        raw_customers = []
        for row in reader:
            if not any((value or "").strip() for value in row.values()):
                continue
            customer = {
                key: (row.get(column, "") if column else "")
                for key, column in columns.items()
            }
            amount = str(customer["totalPurchase"]).strip()
            if "," in amount:
                if "." in amount:
                    if amount.rfind(",") > amount.rfind("."):
                        amount = amount.replace(".", "").replace(",", ".")
                    else:
                        amount = amount.replace(",", "")
                else:
                    amount = amount.replace(",", ".")
            customer["totalPurchase"] = amount or "0"
            raw_customers.append(customer)
            if len(raw_customers) > 500:
                raise HTTPException(status_code=400, detail="Tek seferde en fazla 500 müşteri aktarabilirsiniz.")
        result = await customer_services.import_customers(
            {"customers": raw_customers},
            session["id"],
        )
    except (UnicodeDecodeError, csv.Error) as error:
        return form_error_redirect("/", error)
    except Exception as error:
        return form_error_redirect("/", error)
    return redirect_with_flash(
        "/",
        notice=f"{result['imported']} müşteri aktarıldı; {result['skipped']} kayıt atlandı.",
    )


@forms_router.post("/demo-messages")
async def customer_demo_message_form(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    try:
        await message_services.simulate_messages(
            {
                "customerIds": form.getlist("customerIds"),
                "message": form.get("message", ""),
                "consentConfirmed": form.get("consentConfirmed") == "on",
            },
            session["id"],
        )
    except Exception as error:
        return form_error_redirect("/customers", error)
    return redirect_with_flash("/customers", notice="Demo gönderimi simüle edildi; gerçek SMS gönderilmedi.")
