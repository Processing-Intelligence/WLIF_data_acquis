"""
工艺事件接收与转发（低频控制面，与 50Hz 采集数据面完全分离）。

上位机 CenterControl 的 ProcessEventReporter 在打磨/切削单元状态切换时，
向 POST /api/process/event 上报一个 JSON；本模块：
  1. 更新一份进程内最新快照（供新打开/重连的页面通过 GET /api/process/state 补态）；
  2. 通过现有 WebSocket 连接管理器广播一条 _msgType="process_event" 的事件帧，
     robot.html 据此驱动打磨/切割进度条。

设计要点：
  - 纯内存快照、无数据库写入，事件频率为工序级（每段最多两条），不增加采集负担；
  - 上位机为本机回环弱依赖客户端，平台鉴权默认放行，故此处不强制 JWT；
  - 没有任何 WS 客户端时只更新快照、不广播，接口始终 200，避免上位机重试堆积。
"""
import threading

from fastapi import APIRouter
from pydantic import BaseModel

from app.websocket_manager import manager
from app.routers import records

router = APIRouter(prefix="/api/process", tags=["process"])

_state_lock = threading.Lock()

# 进程内最新工艺快照。finished/error_msg 用于异常结束横幅，active 表示当前是否有段在执行。
_snapshot = {
    "_msgType": "process_snapshot",
    "active": False,
    "finished": False,
    "unit": "",
    "state": 0,
    "program_num": 0,
    "source": "",
    "step_index": 0,
    "step_total": 0,
    "process_index": -1,
    "success": True,
    "error_msg": "",
    "device_connected": True,
    "device_alert": None,
    "ts": 0,
}


class ProcessEventIn(BaseModel):
    type: str = "process_state"
    unit: str = ""
    state: int = 0
    program_num: int = 0
    source: str = ""
    step_index: int = 0
    step_total: int = 0
    process_index: int = -1
    success: bool = True
    error_msg: str = ""
    device: str = ""
    reason: str = ""
    active: bool = False
    ts: int = 0
    # record_ready 事件的记录载荷（其余事件类型下为空，忽略即可）
    category: str = ""
    record_id: str = ""
    file_before: str = ""
    file_after: str = ""
    file_extra: str = ""


@router.post("/event")
async def receive_process_event(ev: ProcessEventIn):
    """接收上位机工艺事件，刷新快照并向所有 WS 客户端广播。"""
    # 检测记录事件（2D/2.5D/点云落盘）分流到记录中心，不走工艺快照逻辑
    if ev.type == "record_ready":
        return await records.handle_record_event(
            records.RecordEventIn(**ev.model_dump()))
    # PLC 链路/急停等设备域告警（poll_error 线程发布），独立于打磨/切削工序进度。
    if ev.type in ("device_offline", "device_online", "estop"):
        with _state_lock:
            if ev.type == "device_offline":
                _snapshot.update({
                    "device_connected": False,
                    "device_alert": {
                        "kind": "device_offline",
                        "message": "PLC 通讯中断（%s）" % (ev.reason or "链路异常"),
                        "ts": ev.ts,
                    },
                    "ts": ev.ts,
                })
            elif ev.type == "estop":
                _snapshot.update({
                    "device_alert": {
                        "kind": "estop",
                        "message": "PLC 设备故障/急停已触发，请检查设备",
                        "ts": ev.ts,
                    },
                    "ts": ev.ts,
                })
            else:  # device_online：链路恢复，清除告警
                _snapshot.update({
                    "device_connected": True,
                    "device_alert": None,
                    "ts": ev.ts,
                })
            snap = dict(_snapshot)
        frame = {
            "_msgType": "process_event",
            "type": ev.type,
            "device": ev.device or "plc",
            "reason": ev.reason or "",
            "active": bool(ev.active),
            "source": ev.source or "",
            "ts": ev.ts,
        }
        if manager.client_count > 0:
            await manager.broadcast(frame)
        return {"ok": True, "snapshot": snap}

    if ev.type == "process_finished":
        with _state_lock:
            _snapshot.update({
                "active": False,
                "finished": True,
                "success": bool(ev.success),
                "error_msg": ev.error_msg or "",
                "process_index": ev.process_index,
                "step_total": ev.step_total,
                "ts": ev.ts,
            })
            snap = dict(_snapshot)
    else:
        running = (ev.state == 1)
        with _state_lock:
            _snapshot.update({
                "_msgType": "process_snapshot",
                "active": running,
                "finished": False,
                "unit": ev.unit or "",
                "state": ev.state,
                "program_num": ev.program_num,
                "source": ev.source or "",
                "step_index": ev.step_index,
                "step_total": ev.step_total,
                "process_index": ev.process_index,
                "success": True,
                "error_msg": "",
                "ts": ev.ts,
            })
            snap = dict(_snapshot)

    # 事件帧与 50Hz 实时数据帧共用一条 WS，前端按 _msgType 分流。
    frame = {
        "_msgType": "process_event",
        "type": ev.type,
        "unit": ev.unit or "",
        "state": ev.state,
        "program_num": ev.program_num,
        "source": ev.source or "",
        "step_index": ev.step_index,
        "step_total": ev.step_total,
        "process_index": ev.process_index,
        "success": bool(ev.success),
        "error_msg": ev.error_msg or "",
        "ts": ev.ts,
    }
    # 无客户端时 broadcast 内部本就会直接返回；这里再判一次避免无谓序列化。
    if manager.client_count > 0:
        await manager.broadcast(frame)
    return {"ok": True, "snapshot": snap}


@router.get("/state")
def get_process_state():
    """供页面首次加载或 WS 重连后拉取当前工艺状态快照。"""
    with _state_lock:
        return dict(_snapshot)
