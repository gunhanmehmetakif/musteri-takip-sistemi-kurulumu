
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse


from config import ORDER_STATUSES
from security import get_python_session, require_authenticated_user
from templating import render_page, redirect_with_flash, form_error_redirect
from validation import validate_uuid
from services import orders as order_services, messages as message_services
from routers.auth import request_object

list_router = APIRouter()
api_router = APIRouter()
messages_router = APIRouter()
pages_router = APIRouter()
forms_router = APIRouter()


@list_router.get("/api/v1/orders")
@list_router.get("/api/orders")
def list_orders(user_id: str = Depends(require_authenticated_user)):
    return order_services.list_orders(user_id)

@api_router.post("/api/v1/orders", status_code=201)
@api_router.post("/api/orders", status_code=201)
async def create_order(request: Request, user_id: str = Depends(require_authenticated_user)):
    return await order_services.create_order(await request_object(request), user_id)

@api_router.patch("/api/v1/orders/{order_id}")
@api_router.patch("/api/orders/{order_id}")
async def update_order(order_id: str, request: Request, user_id: str = Depends(require_authenticated_user)):
    order_id = validate_uuid(order_id, "Geçersiz sipariş numarası.")
    return await order_services.update_order(order_id, await request_object(request), user_id)

@messages_router.post("/api/v1/demo-messages")
@messages_router.post("/api/sms")
async def simulate_messages(request: Request, user_id: str = Depends(require_authenticated_user)):
    return await message_services.simulate_messages(await request_object(request), user_id)

@pages_router.get("/orders")
def orders_page(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    page_data = order_services.get_orders_page_data(session["id"], request.query_params.get("page", "1"))
    return render_page(
        request,
        "orders.html",
        {
            "user": session,
            "active": "orders",
            "orders": page_data["orders"],
            "page": page_data["page"],
            "page_count": page_data["page_count"],
            "filtered_count": page_data["filtered_count"],
            "page_start": (page_data["page"] - 1) * 50 + 1 if page_data["filtered_count"] else 0,
            "page_end": min(page_data["page"] * 50, page_data["filtered_count"]),
            "customers": page_data["customers"],
            "statuses": ORDER_STATUSES,
            "status_labels": {
                "order_received": "Sipariş alındı",
                "preparing": "Hazırlanıyor",
                "shipped": "Kargoda",
                "delivered": "Teslim edildi",
            },
            "notice": request.query_params.get("notice", ""),
            "error": request.query_params.get("error", ""),
        },
    )


@forms_router.post("/orders/create")
async def order_create_form(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    raw_days = str(form.get("estimatedDeliveryDays", "")).strip()
    try:
        days = int(raw_days) if raw_days else None
    except ValueError:
        return redirect_with_flash("/orders", error="Tahmini teslim süresini gün cinsinden tam sayı girin.")
    body = {
        "customerId": form.get("customerId"),
        "itemName": form.get("itemName"),
        "amount": form.get("amount"),
        "deliveryCode": form.get("deliveryCode", ""),
        "estimatedDeliveryDays": days,
    }
    try:
        await order_services.create_order(body, session["id"])
    except Exception as error:
        return form_error_redirect("/orders", error)
    return redirect_with_flash("/orders", notice="Sipariş oluşturuldu.")


@forms_router.post("/orders/{order_id}/status")
async def order_status_form(request: Request, order_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    body = {"status": form.get("status"), "deliveryCode": form.get("deliveryCode", "")}
    try:
        await order_services.update_order(order_id, body, session["id"])
    except Exception as error:
        return form_error_redirect("/orders", error)
    return redirect_with_flash("/orders", notice="Sipariş durumu güncellendi.")


@forms_router.post("/orders/{order_id}/message")
async def order_message_form(request: Request, order_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    message = str(form.get("message", "")).strip()
    try:
        await message_services.simulate_messages(
            {
                "customerIds": [form.get("customerId")],
                "message": message,
                "consentConfirmed": form.get("consentConfirmed") == "on",
            },
            session["id"],
        )
    except Exception as error:
        return form_error_redirect("/orders", error)
    return redirect_with_flash("/orders", notice="Demo bildirimi kaydedildi; gerçek SMS gönderilmedi.")
