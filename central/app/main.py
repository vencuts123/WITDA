from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router
from app.config import NAME, VERSION, database_path
from app.database import initialize


@asynccontextmanager
async def lifespan(application):
    application.state.database = database_path()
    initialize(application.state.database)
    from app.sync import configure
    configure(application.state.database)
    yield


app = FastAPI(title=NAME, version=VERSION, lifespan=lifespan,
              description="M8.4 • Local development server for WITDA Central.")
app.include_router(router)
from app.api.devices import router as devices_router
app.include_router(devices_router)


@app.get("/", tags=["System"])
def root():
    return {"application": NAME, "version": VERSION, "health": "/api/health", "docs": "/docs"}


from fastapi import Request
from fastapi.responses import JSONResponse


@app.middleware("http")
async def local_requests(request: Request, call_next):
    expected = f"127.0.0.1:{request.scope['server'][1]}"
    origin = request.headers.get("origin")
    if request.headers.get("host") != (expected if expected != "127.0.0.1:80" else "127.0.0.1") or (origin and origin != "http://" + expected):
        return JSONResponse({"detail": "Use the local Central address."}, status_code=403)
    return await call_next(request)

from fastapi.responses import FileResponse
from app.config import ROOT
from app.sync import dashboard_data, report_detail


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(ROOT / "dashboard.html", headers={"Cache-Control": "no-store"})


app.get("/api/overview")(dashboard_data)
app.get("/api/reports/{report_id}")(report_detail)


@app.get("/api/reports/{report_id}/pdf")
def download_report_pdf(request: Request, report_id: str):
    from uuid import UUID
    from fastapi import HTTPException, Response
    from app.report_pdf import render_pdf
    try:
        key = UUID(report_id)
    except ValueError:
        raise HTTPException(404, "Unknown report")
    report = report_detail(request, key)
    return Response(render_pdf(report), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="WITDA-{key}.pdf"',
                             "Cache-Control": "no-store"})
