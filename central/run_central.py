import os
import threading
import webbrowser
from app.sync import prepare, work
import socket
import uvicorn
from app.config import HOST, database_path
from app.main import app


def main():
    try:
        port = int(os.getenv("WITDA_CENTRAL_PORT", "8100"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise SystemExit("Choose a WITDA_CENTRAL_PORT from 1 to 65535.")
    with socket.socket() as listener:
        try:
            listener.bind((HOST, port))
        except OSError as exc:
            raise SystemExit(f"Cannot use port {port}. {exc} Set WITDA_CENTRAL_PORT to another port.")
        prepare(database_path())
        print(f"Database    {database_path()}")
        print(f"Health      http://{HOST}:{port}/api/health")
        print(f"Swagger     http://{HOST}:{port}/docs")
        print("Wait for Application startup complete. Press Ctrl+C to stop.", flush=True)
        server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, lifespan="on", access_log=False, proxy_headers=False))
        stop = threading.Event()
        url = f"http://{HOST}:{port}/dashboard"
        print("Central Dashboard opens automatically. Restart Central for a fresh session.", flush=True)
        def background():
            while not server.started:
                if stop.wait(0.1):
                    return
            if os.getenv("WITDA_NO_BROWSER") != "1":
                def open_tab():
                    # Send only a single-use launch ticket in the browser fragment.
                    if not webbrowser.open(url+"#launch="+app.state.launch):
                        print("Could not open the dashboard. Check your default browser and restart Central.")
                threading.Thread(target=open_tab, daemon=True).start()
            work(app, stop)
        worker = threading.Thread(target=background, daemon=True)
        worker.start()
        try:
            server.run(sockets=[listener])
        except KeyboardInterrupt:
            return
        finally:
            stop.set()
            worker.join(5)
        if not server.started:
            raise SystemExit("Central startup failed. See the previous error.")


if __name__ == "__main__":
    main()
