from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from starlette.requests import HTTPConnection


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
