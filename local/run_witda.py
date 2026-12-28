import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

import uvicorn
import webview

from app.main import app
from app.services.desktop_export import DesktopExport

if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent

os.chdir(ROOT)


def get_available_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_server(server, server_thread, url, timeout=30):
    deadline = time.time() + timeout

    while time.time() < deadline:
        if not server_thread.is_alive():
            raise RuntimeError("WITDA server stopped unexpectedly.")

        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.3)

    raise TimeoutError("WITDA server did not start within 30 seconds.")


def main():
    port = get_available_port()
    base_url = f"http://127.0.0.1:{port}"

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="info",
        access_log=True
    )

    server = uvicorn.Server(config)

    server_thread = threading.Thread(
        target=server.run,
        daemon=True,
        name="WITDA-Local-Server"
    )

    print("Starting WITDA Desktop...")
    server_thread.start()

    try:
        wait_for_server(
            server,
            server_thread,
            base_url + "/"
        )

        print("WITDA server ready:", base_url)

        bridge = DesktopExport(base_url, webview.FileDialog.SAVE)
        window = webview.create_window(
            title="WITDA - Workplace IT Diagnostic Assistant",
            url=base_url + "/?desktop=1",
            js_api=bridge,
            width=1360,
            height=850,
            min_size=(950, 650),
            background_color="#111827"
        )

        bridge._attach(window)

        window.events.closed += lambda: setattr(
            server, "should_exit", True
        )

        webview.start(debug=False)

    except Exception as error:
        print("WITDA startup error:", error)
        raise

    finally:
        server.should_exit = True
        server_thread.join(timeout=10)
        print("WITDA Desktop stopped.")


if __name__ == "__main__":
    main()
