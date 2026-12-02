#!/bin/bash
# ============================================================
# 追知工科智采平台 - 停止脚本
# ============================================================

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PID_DIR="$PROJECT_DIR/deploy/pids"

echo "正在停止服务..."

if [ -f "$PID_DIR/backend.pid" ]; then
    PID=$(cat "$PID_DIR/backend.pid")
    if kill -0 "$PID" 2>/dev/null; then
        kill "$PID"
        sleep 2
        if kill -0 "$PID" 2>/dev/null; then
            kill -9 "$PID"
        fi
        echo "  已停止 (PID: $PID)"
    else
        echo "  进程不存在"
    fi
    rm -f "$PID_DIR/backend.pid"
else
    echo "  未找到PID文件"
fi

# 清理残留进程
pkill -f "uvicorn app.main:app" 2>/dev/null || true

echo "服务已停止"
