import logging

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from ..services.daily import DailyArchive, DailyStore


LOG = logging.getLogger(__name__)


def daily_router(store: DailyStore):
    router = APIRouter(prefix="/api/daily")
    archive = DailyArchive()

    @router.get("")
    def read_daily(date: str | None = None):
        state = store.load()
        latest = state.get("latest")
        dates = sorted(set(state.get("dates", [])) | ({latest["date"]} if latest else set()), reverse=True)
        issue = latest
        if date is not None:
            if date not in dates:
                raise HTTPException(404, "没有该日期的日报")
            if not latest or date != latest["date"]:
                try:
                    issue = archive.read(date)
                except (httpx.HTTPError, ValueError) as error:
                    LOG.warning("AI 日报读取历史失败 (%s): %s", date, error)
                    raise HTTPException(502, "暂时无法读取这期日报，请稍后再试。") from error
        return JSONResponse({
            "dates": dates,
            "issue": issue,
            "last_success_at": state.get("last_success_at"),
            "fetch_failed": bool(state.get("last_error")),
        }, headers={"Cache-Control": "no-store"})

    return router
