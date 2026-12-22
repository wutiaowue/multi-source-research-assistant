import json
import logging
import re
from threading import BoundedSemaphore, Lock

import mysql.connector
from langchain_core.tools import tool
from mysql.connector.pooling import MySQLConnectionPool

from ..config import Settings
from ..evidence import current_evidence
from ..services.context import cached_query, evidence_gap, query_cache

logger = logging.getLogger(__name__)
ROW_LIMIT = 240
MAX_MONTH_SPAN = 24
POOL_SIZE = 3
MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
SEGMENTS = {"BEV": "纯电动", "PHEV": "插电混动"}


def database_tool(settings: Settings):
    pool = None
    initialize = Lock()
    slots = BoundedSemaphore(POOL_SIZE)

    def query_sales(start_month: str, end_month: str, segment: str) -> list[dict]:
        nonlocal pool
        with slots:
            with initialize:
                if pool is None:
                    pool = MySQLConnectionPool(
                        pool_size=POOL_SIZE, pool_reset_session=True,
                        host=settings.mysql_host, port=settings.mysql_port, user=settings.mysql_user,
                        password=settings.mysql_password, database=settings.mysql_database,
                        connection_timeout=8, read_timeout=15, write_timeout=15,
                    )
            with pool.get_connection() as connection, connection.cursor(dictionary=True) as cursor:
                cursor.execute(
                    "SELECT period, segment, units, scope FROM monthly_sales "
                    "WHERE period >= %s AND period <= %s AND (%s = '' OR segment = %s) "
                    f"ORDER BY period, segment LIMIT {ROW_LIMIT}",
                    (start_month, end_month, segment, segment),
                )
                return cursor.fetchall()

    @tool
    async def lookup_monthly_sales(start_month: str, end_month: str, segment: str = "") -> str:
        """起止月份用 YYYY-MM。多分类只查一次，省略 segment 返回全部分类。单分类用原名，如纯电动、插电混动。"""
        if not all(MONTH.fullmatch(month) and not month.startswith("0000-") for month in (start_month, end_month)):
            return evidence_gap("查询月份必须为有效的 YYYY-MM。")
        span = (int(end_month[:4]) - int(start_month[:4])) * 12 + int(end_month[5:]) - int(start_month[5:]) + 1
        if not 1 <= span <= MAX_MONTH_SPAN:
            return evidence_gap(f"查询月份需按先后顺序，单次查询最多覆盖 {MAX_MONTH_SPAN} 个月。")
        period = ("sales", start_month, end_month)
        segment = SEGMENTS.get(segment.upper(), segment)
        try:
            full = query_cache.get().get((*period, ""))
            if segment and full is not None and len(all_rows := await full) < ROW_LIMIT:
                rows = [row for row in all_rows if row["segment"] == segment]
            else:
                rows = await cached_query((*period, segment), query_sales, start_month, end_month, segment)
        except mysql.connector.Error:
            logger.warning("MySQL sales lookup failed")
            return evidence_gap("业务数据查询失败，请检查访问权限、数据库连接及 monthly_sales 表。")
        rows = [dict(row) for row in rows]
        for row in rows:
            excerpt = f"{row['segment']}，{row['period']}，销量 {row['units']} 辆，{row['scope']}"
            row["citation"] = current_evidence.get().add_material("业务数据库月度销量", excerpt)
            row["unit"] = "辆"
        return json.dumps(rows, ensure_ascii=False, default=str)

    return lookup_monthly_sales
