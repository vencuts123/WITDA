import os
from pathlib import Path

NAME = "WITDA Central"
VERSION = "0.5.0"
HOST = "127.0.0.1"
ROOT = Path(__file__).resolve().parents[1]


def database_path():
    folder = Path(os.getenv("WITDA_CENTRAL_DATA_DIR") or ROOT / "data")
    return (ROOT / folder).resolve() / "witda_central.db"
