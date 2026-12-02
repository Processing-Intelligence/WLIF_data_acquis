"""
追知工科智采平台 - FastAPI 主入口（极简版）
"""
import os
import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.database import init_db
from app.plc_collector import collector
from app.websocket_manager import manager
from app.routers import auth, users, plc_config, data
from app.routers import file_watch, process, records

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("main")

_broadcast_task = None
# 采集触发事件：采集线程采集完成后跨线程设置，广播协程等待此事件实现即时推送
broadcast_event = asyncio.Event()


async def broadcast_loop():
    """采集触发式广播：采集线程一读到新数据就立即推送，消除轮询等待延迟"""
    logger.info("WebSocket广播任务已启动（采集触发式，低延迟）")
    while True:
        try:
            # 等待采集触发事件，超时100ms兜底（防止回调异常时完全停止推送）
            try:
                await asyncio.wait_for(broadcast_event.wait(), timeout=0.1)
            except asyncio.TimeoutError:
                pass
            broadcast_event.clear()

            if manager.client_count > 0:
                data = collector.latest_data
                if data:
                    # 携带 PLC 真实连接状态，避免前端因持续收到旧数据而误判为"已连接"
                    payload = dict(data)
                    payload["_plc_connected"] = collector.is_connected
                    await manager.broadcast(payload)
        except Exception as e:
            logger.error(f"广播异常: {e}")
            await asyncio.sleep(0.1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _broadcast_task
    logger.info("=" * 50)
    logger.info("  追知工科智采平台 启动中...")
    logger.info("=" * 50)
    init_db()
    collector.start()

    # 设置采集完成回调：采集线程中调用，跨线程唤醒广播协程实现即时推送
    loop = asyncio.get_running_loop()
    collector.on_frame_collected = lambda: loop.call_soon_threadsafe(broadcast_event.set)

    # 启动 WebSocket 广播后台任务
    _broadcast_task = asyncio.create_task(broadcast_loop())
    logger.info("平台启动完成，访问 http://localhost:8021")
    yield
    logger.info("正在停止...")
    collector.on_frame_collected = None
    if _broadcast_task:
        _broadcast_task.cancel()
    collector.stop()
    logger.info("平台已停止")


app = FastAPI(
    title="追知工科智采平台",
    description="西门子PLC数据采集与可视化平台",
    version="2.0.0-lite",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 2026-11-25 数模大文件（/models/）开启浏览器缓存：同一天内重复打开直接命中本地缓存，
# 过期后凭 StaticFiles 的 ETag 协商，文件未变返回 304 不再回传 72MB 实体。
# 仅作用于 /models/ 且 200 响应；robot.html 仍走下方显式 no-cache 路由，API/WebSocket 不受影响。
@app.middleware("http")
async def add_model_cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/models/") and response.status_code == 200:
        response.headers["Cache-Control"] = "public, max-age=86400"
    return response

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(plc_config.router)
app.include_router(data.router)
app.include_router(file_watch.router)
app.include_router(process.router)
app.include_router(records.router)


@app.websocket("/ws/realtime")
async def websocket_realtime(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect(websocket)
    except Exception:
        await manager.disconnect(websocket)


@app.get("/api/health")
def health():
    stats = collector.stats
    return {
        "status": "ok",
        "plc_connected": collector.is_connected,
        "collector_running": collector.is_running,
        "ws_clients": manager.client_count,
        "actual_interval_ms": stats["actual_interval_ms"],
        "read_elapsed_ms": stats["read_elapsed_ms"],
        "frame_count": stats["frame_count"],
        "drop_count": stats["drop_count"],
        "skip_count": stats["skip_count"],
        "write_queue_size": stats["queue_size"],
    }


# 挂载前端静态文件
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
frontend_dist = os.path.join(PROJECT_ROOT, "frontend", "dist")


class SPAStaticFiles(StaticFiles):
    """静态资源正常返回；找不到且为无扩展名的前端 history 路由时回退 index.html。"""
    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as e:
            if e.status_code == 404 and "." not in os.path.basename(path):
                return FileResponse(os.path.join(self.directory, "index.html"))
            raise


if os.path.exists(frontend_dist):
    # robot.html 为频繁更新的 3D 可视化页，禁止缓存，避免 iframe 加载到开发期间的旧副本
    _robot_html_path = os.path.join(frontend_dist, "robot.html")

    @app.get("/robot.html")
    def _robot_html_no_cache():
        return FileResponse(
            _robot_html_path,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    app.mount("/", SPAStaticFiles(directory=frontend_dist, html=True), name="frontend")
    logger.info(f"前端已挂载: {frontend_dist}")
else:
    logger.warning(f"前端目录不存在: {frontend_dist}")

    @app.get("/")
    def root():
        return {"name": "追知工科智采平台", "version": "2.0.0-lite", "status": "running"}
