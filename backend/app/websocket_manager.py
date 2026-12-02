"""
WebSocket 连接管理器 - 实时数据推送
"""
import asyncio
import json
from typing import Set
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        async with self._lock:
            self.active_connections.add(websocket)

    async def disconnect(self, websocket: WebSocket):
        async with self._lock:
            self.active_connections.discard(websocket)

    async def broadcast(self, message: dict):
        """向所有连接的客户端广播数据"""
        if not self.active_connections:
            return
        text = json.dumps(message, ensure_ascii=False, default=str)
        dead = []
        for conn in list(self.active_connections):
            try:
                await conn.send_text(text)
            except Exception:
                dead.append(conn)
        for conn in dead:
            await self.disconnect(conn)

    @property
    def client_count(self) -> int:
        return len(self.active_connections)


manager = ConnectionManager()
