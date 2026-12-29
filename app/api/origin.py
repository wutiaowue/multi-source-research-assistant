from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send


class ProxyOriginHost:
    def __init__(self, app: ASGIApp, *, upstream_host: str, public_host: str):
        self.app = app
        self.upstream_host = upstream_host
        self.public_host = public_host

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] in {"http", "websocket"}:
            headers = MutableHeaders(scope=scope)
            if headers.get("host", "").partition(":")[0].lower() == self.upstream_host:
                # The canonical public host also triggers WorkspaceAuth's proxy-token check.
                headers["host"] = self.public_host
        await self.app(scope, receive, send)


def same_origin(connection: HTTPConnection) -> bool:
    scheme = connection.scope["scheme"]
    scheme = {"ws": "http", "wss": "https"}.get(scheme, scheme)
    host = connection.headers.get("host", "")
    return connection.headers.get("origin") == f"{scheme}://{host}"


def valid_origin(connection: HTTPConnection) -> bool:
    return "origin" not in connection.headers or same_origin(connection)


def install_origin_policy(app: FastAPI, hosts: tuple[str, ...]):
    @app.middleware("http")
    async def check_origin(request: Request, call_next):
        if not valid_origin(request):
            response = JSONResponse({"detail": "跨站请求"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(hosts), www_redirect=False)
