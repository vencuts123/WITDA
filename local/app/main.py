
import json
import logging
from threading import Lock
from time import perf_counter
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from app.diagnostics.pc_health import run_pc_health_diagnostic
from app.diagnostics.network import run_network_diagnostic
from app.diagnostics.printer import run_printer_diagnostic
from app.services.device_service import get_device_information
from app.services.paths import REPORTS_DIR


BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "app" / "frontend"

REPORTS_DIR.mkdir(parents=True, exist_ok=True)

from app.services.report_service import (
    MODULES,
    generate_and_save_report,
)

from app.services.history_service import (
    list_reports,
    get_report_by_id,
)

app = FastAPI(
    title="WITDA",
    description="Workplace IT Diagnostic Assistant",
    version="0.1.0"
)


@app.get("/")
def dashboard():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
def application_health():
    return {
        "application": "WITDA",
        "status": "running",
        "version": "0.1.0"
    }


@app.get("/api/pc-health")
def pc_health():
    try:
        return run_pc_health_diagnostic()

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="PC diagnostic failed. Check the server terminal."
        )


@app.post("/api/pc-health/report")
def save_pc_health_report():
    try:
        result = run_pc_health_diagnostic()

        filename = (
            "PC-Health-"
            + datetime.now().strftime("%Y%m%d-%H%M%S")
            + ".json"
        )

        report_path = REPORTS_DIR / filename

        with report_path.open("w", encoding="utf-8") as file:
            json.dump(result, file, indent=4)

        return {
            "message": "Report saved successfully",
            "filename": filename,
            "report": result
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Report generation failed."
        )

@app.get("/api/network")
def network_diagnostics():
    try:
        return run_network_diagnostic()

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Network diagnostic failed. Check the server terminal."
        )

@app.post("/api/network/report")
def save_network_report():
    try:
        result = run_network_diagnostic()

        filename = (
            "Network-"
            + datetime.now().strftime("%Y%m%d-%H%M%S")
            + ".json"
        )

        report_path = REPORTS_DIR / filename

        with report_path.open("w", encoding="utf-8") as file:
            json.dump(result, file, indent=4)

        return {
            "message": "Network report saved successfully",
            "filename": filename,
            "report": result
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Network report generation failed. Check the server terminal."
        )

from app.diagnostics.windows_storage import (
    run_windows_storage_diagnostic,
)

@app.get("/api/windows-storage")
def windows_storage_diagnostics():
    try:
        return run_windows_storage_diagnostic()

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Windows and Storage diagnostic failed. Check the server terminal."
        )

@app.post("/api/windows-storage/report")
def save_windows_storage_report():
    try:
        result = run_windows_storage_diagnostic()

        filename = (
            "Windows-Storage-"
            + datetime.now().strftime("%Y%m%d-%H%M%S")
            + ".json"
        )

        report_path = REPORTS_DIR / filename

        with report_path.open("w", encoding="utf-8") as file:
            json.dump(result, file, indent=4)

        return {
            "message": "Windows and Storage report saved successfully",
            "filename": filename,
            "report": result,
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Windows and Storage report generation failed."
        )




@app.get("/api/printer")
def printer_diagnostics():
    try:
        return run_printer_diagnostic()

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Printer diagnostic failed. Check the server terminal."
        )


@app.post("/api/printer/report")
def save_printer_report():
    try:
        result = run_printer_diagnostic()

        filename = (
            "Printer-"
            + datetime.now().strftime("%Y%m%d-%H%M%S")
            + ".json"
        )

        report_path = REPORTS_DIR / filename

        with report_path.open("w", encoding="utf-8") as file:
            json.dump(result, file, indent=4)

        return {
            "message": "Printer report saved successfully",
            "filename": filename,
            "report": result,
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Printer report generation failed."
        )
    


# ============================================================
# UNIFIED REPORTS & DIAGNOSTIC HISTORY
# ============================================================

from fastapi import Query

_SCAN_LOCK = Lock()

DIAGNOSTIC_RUNNERS = {
    "pc-health": run_pc_health_diagnostic,
    "network": run_network_diagnostic,
    "windows-storage": run_windows_storage_diagnostic,
    "printer": run_printer_diagnostic,
}

@app.get("/api/device")
def device_information():
    try:
        return get_device_information()

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Device information could not be retrieved.",
        )

@app.post("/api/reports/{module_key}")
def create_module_report(module_key: str):
    if module_key not in MODULES:
        raise HTTPException(
            status_code=404,
            detail="Unsupported diagnostic module.",
        )

    if not _SCAN_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="A diagnostic is already running. Wait for it to finish.")
    try:
        started = perf_counter()
        diagnostic_data = DIAGNOSTIC_RUNNERS[module_key]()
        diagnostic_data["duration_seconds"] = round(perf_counter() - started, 2)
        result = generate_and_save_report(module_key, diagnostic_data)
        result["elapsed_seconds"] = round(perf_counter() - started, 2)
        return result
    except Exception:
        logging.getLogger(__name__).exception("Diagnostic or report save failed for %s", module_key)
        raise HTTPException(status_code=500, detail="Diagnostic or report save could not complete. Check History before retrying.")
    finally:
        _SCAN_LOCK.release()

@app.get("/api/reports")
def diagnostic_report_history(
    module: str | None = Query(default=None),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
):
    try:
        if module and module not in {
            item["category"] for item in MODULES.values()
        }:
            raise HTTPException(
                status_code=400,
                detail="Invalid report module filter.",
            )

        if status and status not in {
            "normal", "warning", "critical", "unknown"
        }:
            raise HTTPException(
                status_code=400,
                detail="Invalid report status filter.",
            )

        return list_reports(
            module=module,
            status=status,
            search=search,
            limit=limit,
        )

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Could not retrieve diagnostic history.",
        )

@app.get("/api/reports/{report_id}")
def diagnostic_report_detail(report_id: str):
    try:
        report = get_report_by_id(report_id)

        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Diagnostic report not found.",
            )

        return report

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Could not retrieve diagnostic report.",
        )

@app.get("/api/reports/{report_id}/pdf")
def download_report_pdf(report_id: str):
    from app.report_pdf import save_pdf
    from app.services.paths import UNIFIED_REPORTS_DIR
    report = diagnostic_report_detail(report_id)
    try:
        path = save_pdf(report, UNIFIED_REPORTS_DIR.parent / "pdf")
    except Exception as error:
        raise HTTPException(503, "PDF unavailable. The saved JSON is unchanged.") from error
    return FileResponse(path, media_type="application/pdf", filename="WITDA-"+path.name,
                        headers={"Cache-Control":"no-store"})

from app.local_policy import install
install(app)
