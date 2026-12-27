import hmac
from time import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from .origin import same_origin

COOKIE_NAME = "research_session"
SESSION_MAX_AGE = 8 * 60 * 60


def missing_token_response():
    return JSONResponse(
        {"detail": "请在后端配置 APP_TOKEN 后重启", "code": "APP_TOKEN_MISSING"},
        status_code=503, headers={"Cache-Control": "no-store"},
    )


def session_signature(token: bytes, expiry: str) -> str:
    return hmac.digest(token, f"research-browser-session:{expiry}".encode("ascii"), "sha256").hex()


def valid_session(token: bytes, cookie: str) -> bool:
    expiry, _, signature = cookie.partition(".")
    if not expiry.isascii() or not expiry.isdecimal() or len(expiry) > 12 or int(expiry) <= int(time()):
        return False
    return hmac.compare_digest(signature.encode(), session_signature(token, expiry).encode("ascii"))


class WorkspaceAuth:
    def __init__(self, app: ASGIApp, *, token: str, proxy_token: str, proxy_host: str | None):
        self.app = app
        self.token = token.encode()
        self.proxy_token = proxy_token.encode()
        self.proxy_host = proxy_host

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        kind = scope["type"]
        path = scope.get("path")
        if kind not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return

        connection = HTTPConnection(scope)
        if (self.proxy_token and connection.url.hostname == self.proxy_host and not hmac.compare_digest(
            connection.headers.get("x-research-proxy-token", "").encode(), self.proxy_token,
        )):
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                await JSONResponse({"detail": "代理认证失败"}, status_code=403)(scope, receive, send)
            return
        if kind == "http" and path == "/api/session" and scope["method"] == "POST":
            await self.app(scope, receive, send)
            return

        header = connection.headers.get("x-app-token", "")
        cookie = connection.cookies.get(COOKIE_NAME, "")
        cookie_allowed = (kind == "http" and scope["method"] in {"GET", "HEAD"}) or same_origin(connection)
        if self.token and (hmac.compare_digest(header.encode(), self.token) or (
            cookie_allowed and valid_session(self.token, cookie)
        )):
            scope.setdefault("state", {})["workspace_authenticated"] = True
            async def send_private(message):
                if message["type"] == "http.response.start":
                    MutableHeaders(scope=message)["Cache-Control"] = "private, no-store"
                await send(message)

            await self.app(scope, receive, send_private if kind == "http" else send)
        elif kind == "http" and path == "/api/health":
            await self.app(scope, receive, send)
        elif kind == "http" and path == "/api/session" and not self.token:
            await missing_token_response()(scope, receive, send)
        elif kind == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            await JSONResponse({"detail": "请先登录工作区"}, status_code=401)(scope, receive, send)


def install_auth(app: FastAPI, token: str, *, proxy_token: str, proxy_host: str | None):
    app.add_middleware(WorkspaceAuth, token=token, proxy_token=proxy_token, proxy_host=proxy_host)

    @app.get("/api/session")
    def session():
        return {"authenticated": True}

    @app.post("/api/session")
    def sign_in(request: Request):
        if not token:
            return missing_token_response()
        if not hmac.compare_digest(request.headers.get("x-app-token", "").encode(), token.encode()):
            return JSONResponse({"detail": "访问令牌不正确"}, status_code=401)
        response = JSONResponse({"authenticated": True}, headers={"Cache-Control": "no-store"})
        expiry = str(int(time()) + SESSION_MAX_AGE)
        response.set_cookie(
            COOKIE_NAME, f"{expiry}.{session_signature(token.encode(), expiry)}", max_age=SESSION_MAX_AGE,
            httponly=True, secure=request.url.scheme == "https", samesite="strict",
        )
        return response
