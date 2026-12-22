from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse


class CodedError(HTTPException):
    def __init__(self, status_code: int, code: str, detail: str):
        super().__init__(status_code, detail)
        self.code = code


async def coded_error_response(_request: Request, error: CodedError):
    return JSONResponse({"code": error.code, "detail": error.detail}, status_code=error.status_code)
