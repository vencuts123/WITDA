"""Loopback and browser request policy for WITDA."""
from secrets import compare_digest, token_urlsafe
from fastapi import Request
from fastapi.responses import JSONResponse


def install(app, *, session=False):
    if session:
        app.state.access_key = token_urlsafe(32)

    @app.middleware("http")
    async def local_policy(request: Request, call_next):
        headers = request.headers
        server = request.scope.get("server")
        port = server[1] if server else None
        host = "127.0.0.1" if port == 80 else f"127.0.0.1:{port}"
        expected = "http://" + host
        local = request.client and request.client.host == "127.0.0.1"
        if (not local or not port or headers.getlist("host") != [host]
                or headers.getlist("origin") not in ([], [expected])
                or headers.get("sec-fetch-site", "none") not in ("same-origin", "none")):
            result = JSONResponse({"detail":"Use the local WITDA window."}, status_code=403)
        elif (session and request.url.path.startswith("/api/") and request.url.path != "/api/health"
              and not compare_digest(headers.get("authorization", "").encode(),
                                     ("Bearer " + app.state.access_key).encode())):
            result = JSONResponse({"detail":"Open the tab from the Central launcher."}, status_code=401)
        else:
            result = await call_next(request)
        result.headers.update({
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'; connect-src 'self'",
        })
        return result
