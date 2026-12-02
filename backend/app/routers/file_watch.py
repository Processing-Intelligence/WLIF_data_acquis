"""
实时点云文件监视路由
- 配置一个本地文件夹绝对路径，后端启动后轮询该文件夹
- 按命名规则 *__data_x.csv / *__data_z.csv 两两配对（同一时间戳前缀）
- 只上报"后端启动之后"新生成的文件
- 前端轮询 poll 接口拿到新文件组，再 download 拉取 CSV 内容，自行做 4x4 矩阵变换与叠加
"""
import os
import re
import time
import logging
from datetime import datetime
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any

logger = logging.getLogger("file_watch")
router = APIRouter(prefix="/api/filewatch", tags=["实时点云文件监视"])

# 后端启动时刻（模块加载即记录）
BOOT_TIME = time.time()

# 运行时状态
_state: Dict[str, Any] = {
    "folder": "",            # 监视文件夹绝对路径
    "running": False,         # 是否已开始监视
    "seen": set(),            # 已上报过的文件组 key（前缀）
    "last_scan": 0.0,
}

# 文件名：2026-09-16-19_31_54_data_x.csv / ..._data_z.csv
_X_RE = re.compile(r"^(.*)_data_x\.csv$", re.IGNORECASE)
_Z_RE = re.compile(r"^(.*)_data_z\.csv$", re.IGNORECASE)


class WatchConfig(BaseModel):
    folder: str


def _list_pairs(folder: str) -> List[Dict[str, str]]:
    """扫描文件夹，返回已配对且 mtime>=BOOT_TIME 的 (x,z) 文件组，按时间升序"""
    if not folder or not os.path.isdir(folder):
        return []
    xs: Dict[str, str] = {}
    zs: Dict[str, str] = {}
    try:
        for name in os.listdir(folder):
            full = os.path.join(folder, name)
            if not os.path.isfile(full):
                continue
            mtime = os.path.getmtime(full)
            if mtime < BOOT_TIME - 1.0:   # 只收后端启动后生成的（留1s容差）
                continue
            mx = _X_RE.match(name)
            mz = _Z_RE.match(name)
            if mx:
                xs[mx.group(1)] = name
            elif mz:
                zs[mz.group(1)] = name
    except Exception as e:
        logger.warning(f"扫描文件夹失败: {e}")
        return []
    pairs = []
    for prefix in xs:
        if prefix in zs:
            xn, zn = xs[prefix], zs[prefix]
            try:
                mt = os.path.getmtime(os.path.join(folder, xn))
            except OSError:
                mt = 0.0
            pairs.append({"prefix": prefix, "x": xn, "z": zn, "mtime": mt})
    pairs.sort(key=lambda p: p["mtime"])
    return pairs


@router.post("/config")
def set_config(req: WatchConfig):
    folder = os.path.abspath(os.path.expanduser(req.folder.strip()))
    if not os.path.isdir(folder):
        raise HTTPException(status_code=400, detail=f"文件夹不存在或不可访问: {folder}")
    _state["folder"] = folder
    _state["running"] = True
    _state["seen"] = set()   # 重新开始监视，清空已上报记录
    logger.info(f"开始监视点云文件夹: {folder}")
    return {"ok": True, "folder": folder, "boot_time": BOOT_TIME}


@router.get("/poll")
def poll():
    """返回自上次以来新出现的文件组（前端轮询）"""
    folder = _state["folder"]
    if not folder or not _state["running"]:
        return {"running": False, "new": []}
    pairs = _list_pairs(folder)
    new_pairs = []
    for p in pairs:
        if p["prefix"] not in _state["seen"]:
            _state["seen"].add(p["prefix"])
            new_pairs.append({"x": p["x"], "z": p["z"]})
    _state["last_scan"] = time.time()
    return {"running": True, "folder": folder, "new": new_pairs,
            "total_seen": len(_state["seen"])}


@router.get("/download")
def download(name: str = Query(...)):
    """读取文件夹内指定 CSV 文本（防路径穿越）"""
    folder = _state["folder"]
    if not folder:
        raise HTTPException(status_code=400, detail="未配置监视文件夹")
    # 只取 basename，禁止 .. 与绝对路径
    safe = os.path.basename(name)
    full = os.path.join(folder, safe)
    if not os.path.isfile(full):
        raise HTTPException(status_code=404, detail=f"文件不存在: {safe}")
    try:
        with open(full, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取失败: {e}")
    return {"name": safe, "text": text}
