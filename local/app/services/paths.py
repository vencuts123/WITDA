from pathlib import Path

REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports"
UNIFIED_REPORTS_DIR = REPORTS_DIR / "unified"
UNIFIED_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
