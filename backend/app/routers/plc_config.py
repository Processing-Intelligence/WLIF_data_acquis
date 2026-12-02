"""
PLC配置路由 - 连接配置 + 动态数据点管理
"""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Any
from app.database import get_db, get_plc_points
from app.auth import get_current_user, require_operator
from app.plc_collector import collector

router = APIRouter(prefix="/api/plc", tags=["PLC配置"])


# ============ 数据模型 ============
class ConnConfig(BaseModel):
    name: str = "默认PLC"
    ip: str
    rack: int = 0
    slot: int = 1
    collect_interval_ms: int = 50


class PointItem(BaseModel):
    id: Optional[int] = None
    name: str
    db_number: int = Field(ge=1, le=65535)
    offset: int = Field(ge=0, le=65535)
    bit_offset: int = Field(ge=0, le=7, default=0)
    data_type: str = "INT"  # BOOL / BYTE / INT / REAL
    is_trigger: int = 0
    sort_order: int = 0
    enabled: int = 1

    @field_validator("offset", mode="before")
    @classmethod
    def _reject_non_integer_offset(cls, v):
        # 拒绝 0.1 这类小数偏移，避免被 int 静默截断为 0
        if isinstance(v, float) and not v.is_integer():
            raise ValueError(f"字节偏移必须为整数，不能为小数: {v}")
        return v

    @field_validator("data_type")
    @classmethod
    def _check_data_type(cls, v):
        if v not in ("BOOL", "BYTE", "INT", "REAL"):
            raise ValueError(f"不支持的数据类型: {v}")
        return v

    @field_validator("bit_offset")
    @classmethod
    def _check_bit_offset(cls, v):
        if v < 0 or v > 7:
            raise ValueError(f"位偏移必须在 0-7 之间: {v}")
        return v


class TestRequest(BaseModel):
    ip: str
    rack: int = 0
    slot: int = 1

# ============ 写入数据模型 ============
class WritePointRequest(BaseModel):
    name: str
    value: Any

class WriteBatchRequest(BaseModel):
    items: List[dict]  # [{"name": "xxx", "value": 123}, ...]


# ============ 连接配置 ============
@router.get("/config")
def get_config(current_user=Depends(get_current_user)):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM plc_config WHERE id=1").fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="PLC配置不存在")
        cfg = dict(row)
        cfg["is_connected"] = collector.is_connected
        return cfg


@router.post("/config")
def save_config(req: ConnConfig, current_user=Depends(require_operator)):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        exists = conn.execute("SELECT 1 FROM plc_config WHERE id=1").fetchone()
        if exists:
            conn.execute(
                "UPDATE plc_config SET name=?, ip=?, rack=?, slot=?, collect_interval_ms=?, updated_at=? WHERE id=1",
                (req.name, req.ip, req.rack, req.slot, req.collect_interval_ms, now)
            )
        else:
            conn.execute(
                "INSERT INTO plc_config (id, name, ip, rack, slot, collect_interval_ms, updated_at) VALUES (1,?,?,?,?,?,?)",
                (1, req.name, req.ip, req.rack, req.slot, req.collect_interval_ms, now)
            )
    collector.reload_config()
    return get_config(current_user)


# ============ 数据点管理 ============
@router.get("/points")
def list_points(current_user=Depends(get_current_user)):
    return get_plc_points(only_enabled=False)


@router.post("/points")
def save_points(points: List[PointItem], current_user=Depends(require_operator)):
    """批量保存数据点（全量覆盖）"""
    with get_db() as conn:
        conn.execute("DELETE FROM plc_points")
        for idx, p in enumerate(points):
            conn.execute(
                "INSERT INTO plc_points (name, db_number, offset, bit_offset, data_type, is_trigger, sort_order, enabled) VALUES (?,?,?,?,?,?,?,?)",
                (p.name, p.db_number, p.offset, p.bit_offset, p.data_type, p.is_trigger, idx, p.enabled)
            )
    collector.reload_config()
    return {"message": f"已保存{len(points)}个数据点", "points": get_plc_points(only_enabled=False)}


@router.post("/point")
def add_point(point: PointItem, current_user=Depends(require_operator)):
    """新增单个数据点"""
    with get_db() as conn:
        cursor = conn.execute(
            "INSERT INTO plc_points (name, db_number, offset, bit_offset, data_type, is_trigger, sort_order, enabled) VALUES (?,?,?,?,?,?,?,?)",
            (point.name, point.db_number, point.offset, point.bit_offset, point.data_type, point.is_trigger, point.sort_order, point.enabled)
        )
        pid = cursor.lastrowid
    collector.reload_config()
    return {"id": pid, "message": "添加成功"}


@router.put("/point/{point_id}")
def update_point(point_id: int, point: PointItem, current_user=Depends(require_operator)):
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM plc_points WHERE id=?", (point_id,)).fetchone():
            raise HTTPException(status_code=404, detail="数据点不存在")
        conn.execute(
            "UPDATE plc_points SET name=?, db_number=?, offset=?, bit_offset=?, data_type=?, is_trigger=?, sort_order=?, enabled=? WHERE id=?",
            (point.name, point.db_number, point.offset, point.bit_offset, point.data_type, point.is_trigger, point.sort_order, point.enabled, point_id)
        )
    collector.reload_config()
    return {"message": "更新成功"}


@router.delete("/point/{point_id}")
def delete_point(point_id: int, current_user=Depends(require_operator)):
    with get_db() as conn:
        conn.execute("DELETE FROM plc_points WHERE id=?", (point_id,))
    collector.reload_config()
    return {"message": "删除成功"}


# ============ 连接测试 ============
@router.post("/test")
def test_connection(req: TestRequest, current_user=Depends(get_current_user)):
    try:
        import snap7
        client = snap7.client.Client()
        client.connect(req.ip, req.rack, req.slot)
        connected = client.get_connected()
        client.disconnect()
        if connected:
            return {"success": True, "message": "PLC连接成功"}
        return {"success": False, "message": "PLC连接失败"}
    except Exception as e:
        return {"success": False, "message": f"连接异常: {str(e)}"}


# ============ 实时数据 ============
@router.get("/realtime")
def get_realtime_data(current_user=Depends(get_current_user)):
    data = collector.latest_data
    if not data:
        return {"connected": collector.is_connected, "data": None, "points": get_plc_points()}
    return {"connected": collector.is_connected, "data": data, "points": get_plc_points()}


@router.post("/reload")
def reload_config(current_user=Depends(require_operator)):
    collector.reload_config()
    return {"message": "配置已重载"}

# ============ PLC写入（监控强制） ============
@router.post("/write")
def write_point(req: WritePointRequest, current_user=Depends(require_operator)):
    """写入单个数据点到PLC"""
    try:
        result = collector.write_point(req.name, req.value)
        return result
    except (ValueError, ConnectionError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/write-batch")
def write_points_batch(req: WriteBatchRequest, current_user=Depends(require_operator)):
    """批量写入多个数据点到PLC"""
    if not req.items:
        raise HTTPException(status_code=400, detail="写入列表不能为空")
    result = collector.write_points_batch(req.items)
    return result
