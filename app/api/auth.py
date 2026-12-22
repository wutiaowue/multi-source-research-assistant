import hmac

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

COOKIE_NAME = "research_session"


def browser_key(token: bytes) -> bytes:
    return hmac.digest(token, b"research-browser-session", "sha256").hex().encode("ascii")


class WorkspaceAuth:
    def __init__(self, app: ASGIApp, *, token: str):
        self.app = app
        self.token = token.encode()
        self.session_key = browser_key(self.token)

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        kind = scope["type"]
        path = scope.get("path")
        if kind not in {"http", "websocket"} or (
            kind == "http" and (path == "/api/health" or (
                path == "/api/session" and scope["method"] == "POST"
            ))
        ):
            await self.app(scope, receive, send)
            return

        connection = HTTPConnection(scope)
        header = connection.headers.get("x-app-token", "")
        cookie = connection.cookies.get(COOKIE_NAME, "")
        origin = connection.headers.get("origin")
        scheme = {"ws": "http", "wss": "https"}.get(scope["scheme"], scope["scheme"])
        same_origin = origin == f"{scheme}://{connection.headers.get('host', '')}"
        cookie_allowed = (same_origin if kind == "websocket"
                          else scope["method"] in {"GET", "HEAD"} or same_origin)
        if self.token and (hmac.compare_digest(header.encode(), self.token) or (
            cookie_allowed and hmac.compare_digest(cookie.encode(), self.session_key)
        )):
            async def send_private(message):
                if message["type"] == "http.response.start":
                    MutableHeaders(scope=message)["Cache-Control"] = "private, no-store"
                await send(message)

            await self.app(scope, receive, send_private if kind == "http" else send)
        elif kind == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            await JSONResponse({"detail": "请先登录工作区"}, status_code=401)(scope, receive, send)


def install_auth(app: FastAPI, token: str):
    app.add_middleware(WorkspaceAuth, token=token)

    @app.get("/api/session")
    def session():
        return {"authenticated": True}

    @app.post("/api/session")
    def sign_in(request: Request):
        if not token:
            return JSONResponse({"detail": "请在后端配置 APP_TOKEN 后重启"}, status_code=503)
        if not hmac.compare_digest(request.headers.get("x-app-token", "").encode(), token.encode()):
            return JSONResponse({"detail": "访问令牌不正确"}, status_code=401)
        response = JSONResponse({"authenticated": True}, headers={"Cache-Control": "no-store"})
        response.set_cookie(
            COOKIE_NAME, browser_key(token.encode()).decode("ascii"),
            httponly=True, secure=request.url.scheme == "https", samesite="strict",
        )
        return response
