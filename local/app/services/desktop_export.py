"""Native export for the local WebView window. Only saved reports are eligible."""
import logging
import os
import tempfile
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit
from uuid import UUID

from app.services.history_service import get_report_by_id
from app.services.paths import UNIFIED_REPORTS_DIR
from app.report_pdf import save_pdf


class DesktopExport:
    def __init__(self, origin, dialog_type, *, dialog=None):
        self._origin = urlsplit(origin)
        self._window = None
        self._dialog_type = dialog_type
        self._dialog = dialog
        self._lock = Lock()

    def _attach(self, window):
        self._window = window

    def _valid_origin(self):
        if not self._window:
            return False
        current = urlsplit(self._window.get_current_url() or "")
        return (current.scheme, current.netloc, current.path) == (
            self._origin.scheme, self._origin.netloc, "/"
        )

    def export_report(self, report_id, kind):
        if kind not in ("pdf", "json"):
            return {"status": "error", "message": "Unsupported report format."}
        try:
            key = str(UUID(str(report_id)))
            if len(str(report_id)) != 36 or str(report_id).lower() != key:
                raise ValueError
        except (TypeError, ValueError, AttributeError):
            return {"status": "error", "message": "Invalid report ID."}
        if not self._lock.acquire(blocking=False):
            return {"status": "error", "message": "An export is already open."}
        try:
            if not self._valid_origin():
                return {"status": "error", "message": "Open the WITDA Local dashboard."}
            report = get_report_by_id(key)
            if report is None:
                return {"status": "error", "message": "Saved report not found. Refresh History."}
            source = (save_pdf(report, UNIFIED_REPORTS_DIR.parent / "pdf")
                      if kind == "pdf" else UNIFIED_REPORTS_DIR / (key + ".json"))
            if not source.is_file():
                return {"status": "error", "message": "Saved file unavailable. Open History to retry."}
            dialog = self._dialog or self._window.create_file_dialog
            selected = dialog(self._dialog_type, save_filename=f"WITDA-{key}.{kind}",
                              file_types=(f"{kind.upper()} (*.{kind})",))
            if not selected:
                return {"status": "cancelled"}
            if not self._valid_origin():
                return {"status": "error", "message": "Dashboard changed. Export cancelled."}
            target = Path(selected if isinstance(selected, str) else selected[0])
            # No extension guessing or silent overwrite of another stored report.
            if target.suffix.lower() != "." + kind:
                return {"status": "error", "message": f"Choose a .{kind} filename."}
            if target.resolve() == source.resolve():
                return {"status": "saved", "filename": target.name}
            if target.resolve().is_relative_to(UNIFIED_REPORTS_DIR.parent.resolve()):
                return {"status": "error", "message": "Choose a folder outside the WITDA report store."}
            if not target.parent.is_dir():
                return {"status": "error", "message": "Destination folder does not exist."}
            if target.is_symlink():
                return {"status": "error", "message": "Choose a regular file destination."}
            with source.open("rb") as f:
                with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                    temporary = Path(stream.name)
                    try:
                        while chunk := f.read(1024 * 1024):
                            stream.write(chunk)
                        stream.flush()
                        os.fsync(stream.fileno())
                    except BaseException:
                        stream.close()
                        temporary.unlink(missing_ok=True)
                        raise
            try:
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
            return {"status": "saved", "filename": target.name}
        except Exception:
            logging.getLogger(__name__).exception("Native report export failed")
            return {"status": "error", "message": "Could not export. Check folder permissions and free space. Original report is preserved."}
        finally:
            self._lock.release()
