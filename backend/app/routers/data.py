"""
数据查询路由 - 历史数据查询、Excel下载（动态字段版）
"""
import io
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import List, Optional
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from app.database import get_db, query_history as db_query_history, get_plc_points
from app.auth import get_current_user

router = APIRouter(prefix="/api/data", tags=["数据查询"])


class HistoryQuery(BaseModel):
    start_time: str
    end_time: str
    fields: Optional[List[str]] = None  # 数据点名称列表，为空查全部


@router.post("/history")
def query_history(req: HistoryQuery, current_user=Depends(get_current_user)):
    # 如果指定了字段，需要先找到对应的 point_ids
    point_ids = None
    if req.fields:
        with get_db() as conn:
            placeholders = ",".join(["?"] * len(req.fields))
            rows = conn.execute(
                f"SELECT id FROM plc_points WHERE name IN ({placeholders})",
                req.fields
            ).fetchall()
            point_ids = [r["id"] for r in rows]
            if not point_ids:
                return {"count": 0, "data": []}

    rows = db_query_history(req.start_time, req.end_time, point_ids)
    if not rows:
        return {"count": 0, "data": []}

    # 降采样
    max_points = 5000
    if len(rows) > max_points:
        step = len(rows) // max_points
        rows = rows[::step]

    return {"count": len(rows), "data": rows}


@router.post("/download")
def download_excel(req: HistoryQuery, current_user=Depends(get_current_user)):
    point_ids = None
    if req.fields:
        with get_db() as conn:
            placeholders = ",".join(["?"] * len(req.fields))
            rows = conn.execute(
                f"SELECT id, name FROM plc_points WHERE name IN ({placeholders})",
                req.fields
            ).fetchall()
            point_ids = [r["id"] for r in rows]
            field_names = [r["name"] for r in rows]
    else:
        field_names = [p["name"] for p in get_plc_points() if not p["is_trigger"]]

    rows = db_query_history(req.start_time, req.end_time, point_ids)
    if not rows:
        raise HTTPException(status_code=404, detail="该时间段无数据")

    headers = ["记录时间"] + field_names

    wb = Workbook()
    ws = wb.active
    ws.title = "采集数据"

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    for row_idx, row in enumerate(rows, 2):
        ws.cell(row=row_idx, column=1, value=row.get("time", ""))
        for col_idx, field in enumerate(field_names, 2):
            ws.cell(row=row_idx, column=col_idx, value=row.get(field, ""))

    # 自动列宽
    for col in range(1, len(headers) + 1):
        max_len = len(str(headers[col - 1]))
        for r in range(2, min(len(rows) + 2, 100)):
            val = ws.cell(row=r, column=col).value
            if val:
                max_len = max(max_len, len(str(val)))
        col_letter = chr(64 + col) if col <= 26 else "A" + chr(64 + col - 26)
        ws.column_dimensions[col_letter].width = min(max_len + 4, 30)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    filename = f"plc_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/fields")
def get_field_info(current_user=Depends(get_current_user)):
    """获取所有可查询数据点（排除触发信号）"""
    points = get_plc_points()
    return [{"key": p["name"], "name": p["name"], "data_type": p["data_type"]} for p in points if not p["is_trigger"]]
