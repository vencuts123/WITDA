"""Standalone source launcher for a new checkout."""
import socket
import threading
import time
import uvicorn
import webview
from app.main import app


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            deadline=time.monotonic()+30
            while not server.started:
                if not thread.is_alive() or time.monotonic()>deadline:
                    raise RuntimeError("WITDA Local could not start")
                time.sleep(.1)
            webview.create_window("WITDA Local",f"http://127.0.0.1:{port}",width=1360,height=850,min_size=(950,650))
            webview.start(debug=False)
        finally:
            server.should_exit=True
            thread.join(10)


if __name__=="__main__":
    main()
