"""
检测记录中心（2D 视觉 / 2.5D 轮廓 / 3D 点云）

职责：
  1. 磁盘扫描：页面打开即可看到工艺进程已落盘的全部历史记录（不限于后端启动后）；
  2. 事件接入：接收 ProcessEventReporter 转发的 record_ready 事件，合并进记录列表并
     通过现有 WebSocket 广播，前端无需轮询即可增量刷新；
  3. 文件服务：在各类别白名单根目录内提供 BMP/CSV/JSON 下载，杜绝路径穿越。

设计要点：
  - 纯进程内状态 + 磁盘实时扫描，不引入新表；后端重启后历史记录由扫描重建；
  - 事件记录以 record_id 为主键覆盖扫描基线（事件携带更完整的前/后槽位信息）；
  - C++ 侧相对路径（./tmp、./depend）统一映射到 CENTER_CONTROL_ROOT 绝对路径。
"""
import os
import re
import threading
import logging
from datetime import datetime
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.websocket_manager import manager
from app.config import settings

logger = logging.getLogger("records")
router = APIRouter(prefix="/api/records", tags=["检测记录"])

CATEGORY_DIRS = {
    "vision2d": settings.RECORD_VISION2D_DIR,
    "profile25d": settings.RECORD_PROFILE25D_DIR,
    "pointcloud": settings.RECORD_POINTCLOUD_DIR,
}

_lock = threading.RLock()
# 事件权威记录：category -> record_id -> record dict
_event_records = {cat: {} for cat in CATEGORY_DIRS}

_PC_X_RE = re.compile(r"^(?P<rid>.+)_data_x\.csv$", re.IGNORECASE)
_PC_Z_RE = re.compile(r"^(?P<rid>.+)_data_z\.csv$", re.IGNORECASE)
_PC_ALL_RE = re.compile(r"^(?P<rid>.+)_data\.csv$", re.IGNORECASE)
_PF_RAW_RE = re.compile(r"^SrlinkDataRawEC_(?P<rid>.+)\.csv$", re.IGNORECASE)
_PF_DEAL_RE = re.compile(r"^SrlinkDataDealEC_(?P<rid>.+)\.csv$", re.IGNORECASE)
_PF_JSON_RE = re.compile(r"^SrlinkDataEC_(?P<rid>.+)\.json$", re.IGNORECASE)


class RecordEventIn(BaseModel):
    type: str = "record_ready"
    category: str = ""
    record_id: str = ""
    program_num: int = 0
    file_before: str = ""
    file_after: str = ""
    file_extra: str = ""
    source: str = ""
    ts: int = 0


def _resolve(path: str) -> str:
    """C++ 相对路径（./tmp、./depend）映射为绝对路径，绝对路径原样返回。"""
    if not path:
        return ""
    if path.startswith("./") or (not path.startswith("/")):
        return os.path.normpath(os.path.join(settings.CENTER_CONTROL_ROOT, path.lstrip("./")))
    return os.path.normpath(path)


def _to_rel(category: str, abs_path: str) -> str:
    """转成相对类别根目录的安全相对路径；不属于该根则返回空。"""
    if not abs_path:
        return ""
    root = os.path.realpath(CATEGORY_DIRS[category])
    real = os.path.realpath(abs_path)
    if real != root and not real.startswith(root + os.sep):
        return ""
    return os.path.relpath(real, root)


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _make_record(rid: str, category: str, before: str, after: str,
                 extra: str = "", program_num: int = 0, origin: str = "scan") -> dict:
    return {
        "id": rid,
        "category": category,
        "program_num": program_num,
        "before_rel": _to_rel(category, before),
        "after_rel": _to_rel(category, after),
        "extra_rel": _to_rel(category, extra),
        "mtime": max(_mtime(p) for p in (before, after, extra) if p),
        "origin": origin,
    }


# ----------------------------------------------------------------------------
# 磁盘扫描：每个类别一套配对规则
# ----------------------------------------------------------------------------

def _scan_vision2d() -> dict:
    root = CATEGORY_DIRS["vision2d"]
    out = {}
    if not os.path.isdir(root):
        return out
    for name in os.listdir(root):
        full = os.path.join(root, name)
        if os.path.isfile(full) and name.lower().endswith(".bmp"):
            rid = os.path.splitext(name)[0]
            # 历史归档单帧：前/后槽位都指向该图，事件记录到达后以事件版本覆盖
            out[rid] = _make_record(rid, "vision2d", full, full)
    return out


def _scan_profile25d() -> dict:
    root = CATEGORY_DIRS["profile25d"]
    raws, deals, jsons = {}, {}, {}
    if os.path.isdir(root):
        for name in os.listdir(root):
            full = os.path.join(root, name)
            if not os.path.isfile(full):
                continue
            m = _PF_RAW_RE.match(name)
            if m:
                raws[m.group("rid")] = full
                continue
            m = _PF_DEAL_RE.match(name)
            if m:
                deals[m.group("rid")] = full
                continue
            m = _PF_JSON_RE.match(name)
            if m:
                jsons[m.group("rid")] = full
    out = {}
    for rid, raw in raws.items():
        # 记录 id 与 C++ 事件 record_id（"SrlinkDataEC_<时间戳>"）保持一致，保证事件覆盖扫描基线
        qualified = "SrlinkDataEC_" + rid
        out[qualified] = _make_record(qualified, "profile25d", raw, deals.get(rid, ""), jsons.get(rid, ""))
    return out


def _scan_pointcloud() -> dict:
    root = CATEGORY_DIRS["pointcloud"]
    xs, zs, alls = {}, {}, {}
    if os.path.isdir(root):
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                full = os.path.join(dirpath, name)
                mx, mz, ma = _PC_X_RE.match(name), _PC_Z_RE.match(name), _PC_ALL_RE.match(name)
                if mx:
                    xs[os.path.relpath(full, root)] = (mx.group("rid"), full)
                elif mz:
                    zs[os.path.relpath(full, root)] = (mz.group("rid"), full)
                elif ma:
                    alls[os.path.relpath(full, root)] = (ma.group("rid"), full)
    out = {}
    for x_rel, (rid, x_full) in xs.items():
        z_rel = x_rel.replace("_data_x.csv", "_data_z.csv")
        a_rel = x_rel.replace("_data_x.csv", "_data.csv")
        z_full = zs.get(z_rel, ("", ""))[1]
        a_full = alls.get(a_rel, ("", ""))[1]
        # 程序号取相对路径首段（depend/<程序号>/...）
        program_num = 0
        head = x_rel.split(os.sep, 1)[0]
        if head.isdigit():
            program_num = int(head)
        # 点云记录 id 带上程序号前缀，避免不同程序号同秒碰撞
        qualified = "%s/%s" % (head, rid) if os.sep in x_rel else rid
        out[qualified] = _make_record(qualified, "pointcloud", x_full, z_full, a_full, program_num)
    return out


_SCANNERS = {
    "vision2d": _scan_vision2d,
    "profile25d": _scan_profile25d,
    "pointcloud": _scan_pointcloud,
}


def _list_merged(category: str) -> list:
    """磁盘基线 + 事件覆盖合并，按记录 id（时间戳字典序）升序返回。"""
    with _lock:
        merged = _SCANNERS[category]()
        for rid, rec in _event_records[category].items():
            # 事件优先：同 id 用事件的完整槽位覆盖扫描版本，事件独有记录直接追加
            merged[rid] = dict(rec)
        return sorted(merged.values(), key=lambda r: r["id"])


async def handle_record_event(ev: RecordEventIn) -> dict:
    """供 process 路由分流调用：校验、入库并向 WS 广播。"""
    category = ev.category
    if category not in CATEGORY_DIRS:
        raise HTTPException(status_code=400, detail="未知记录类别: %s" % category)
    if not ev.record_id:
        raise HTTPException(status_code=400, detail="record_id 不能为空")

    before, after, extra = _resolve(ev.file_before), _resolve(ev.file_after), _resolve(ev.file_extra)
    # 路径白名单校验：所有非空文件必须位于该类别根目录内
    for p in (before, after, extra):
        if p and not _to_rel(category, p):
            logger.warning("record event path out of whitelist: %s", p)
            raise HTTPException(status_code=400, detail="文件路径越界，已拒绝")

    # 点云扫描基线 id 规则为 "<程序号>/<时间戳>"；C++ 事件仅上报时间戳，此处补齐前缀，
    # 使事件记录与同文件扫描记录按同一 id 合并，避免重复
    record_id = ev.record_id
    if category == "pointcloud" and "/" not in record_id and ev.program_num:
        record_id = "%s/%s" % (ev.program_num, record_id)

    rec = _make_record(record_id, category, before, after, extra,
                       ev.program_num, origin="event")
    with _lock:
        _event_records[category][record_id] = rec
    logger.info("record_ready 入库: %s/%s", category, record_id)

    if manager.client_count > 0:
        await manager.broadcast({"_msgType": "record_event", "record": rec})
    return {"ok": True, "record": rec}


# 注意：/file 静态路径必须声明在 /{category} 之前，否则会被通配路由吞掉
@router.get("/file")
def get_record_file(category: str = Query(...), rel: str = Query(...)):
    """白名单文件服务：rel 为相对类别根目录的路径，禁止绝对路径与穿越。"""
    if category not in CATEGORY_DIRS:
        raise HTTPException(status_code=404, detail="未知记录类别")
    if rel.startswith("/") or ".." in rel.replace("\\", "/").split("/"):
        raise HTTPException(status_code=400, detail="非法文件路径")
    root = os.path.realpath(CATEGORY_DIRS[category])
    full = os.path.realpath(os.path.join(root, rel))
    if not (full == root or full.startswith(root + os.sep)) or not os.path.isfile(full):
        raise HTTPException(status_code=404, detail="文件不存在或越界")
    from fastapi.responses import FileResponse
    return FileResponse(full, filename=os.path.basename(full))


@router.get("/{category}")
def list_category_records(category: str):
    """返回某类别全部记录（升序，前端默认定位末条即最新）。"""
    if category not in CATEGORY_DIRS:
        raise HTTPException(status_code=404, detail="未知记录类别")
    records = _list_merged(category)
    return {"category": category, "total": len(records), "records": records}
