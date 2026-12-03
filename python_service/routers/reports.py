
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse


from security import get_python_session, require_authenticated_user
from templating import render_page
from services import reports as report_services

api_router = APIRouter()
pages_router = APIRouter()


@api_router.get("/api/v1/reports")
@api_router.get("/api/reports")
def get_reports(user_id: str = Depends(require_authenticated_user)):
    return report_services.get_reports(user_id)

@pages_router.get("/reports")
def reports_page(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    reports = report_services.get_reports(session["id"])
    return render_page(
        request,
        "reports.html",
        {
            "user": session,
            "active": "reports",
            "reports": reports,
            "notice": request.query_params.get("notice", ""),
            "error": request.query_params.get("error", ""),
        },
    )
