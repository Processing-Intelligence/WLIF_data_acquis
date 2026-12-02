#!/bin/bash
# ============================================================
# 追知工科智采平台 - 启动脚本（极简版）
# ============================================================
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"
PID_DIR="$PROJECT_DIR/deploy/pids"
LOG_FILE="$PID_DIR/backend.log"
PID_FILE="$PID_DIR/backend.pid"
mkdir -p "$PID_DIR"

echo "============================================"
echo "  追知工科智采平台 - 启动"
echo "============================================"

# 检查是否已在运行
if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "  [警告] 服务已在运行 (PID: $(cat "$PID_FILE"))，无需重复启动"
    echo "  如需重启，请先执行: bash deploy/stop.sh"
    exit 0
fi

# 检测并终止占用 8021 端口的旧进程（防止手动启动的残留进程）
if command -v lsof >/dev/null 2>&1; then
    OLD_PID=$(lsof -ti:8021 2>/dev/null || true)
    if [ -n "$OLD_PID" ]; then
        echo "  [提示] 检测到 8021 端口被占用 (PID: $OLD_PID)，正在终止旧进程..."
        kill $OLD_PID 2>/dev/null || true
        sleep 2
        kill -9 $OLD_PID 2>/dev/null || true
        sleep 1
    fi
fi

cd "$BACKEND_DIR"

# 确定 Python 解释器（优先用项目 venv，绝对路径避免 PATH 问题）
if [ -x "$BACKEND_DIR/venv/bin/python" ]; then
    PYTHON="$BACKEND_DIR/venv/bin/python"
    echo "  使用虚拟环境: $BACKEND_DIR/venv"
else
    PYTHON="python3"
    echo "  [警告] 未找到 venv，使用系统 python3"
fi

# 检查 uvicorn 是否可用
if ! "$PYTHON" -c "import uvicorn" 2>/dev/null; then
    echo "  [错误] 当前 Python 环境未安装 uvicorn，请先运行: bash deploy/install.sh"
    exit 1
fi

# 启动后端（用 python -m uvicorn，不依赖 PATH 中的 uvicorn 可执行文件）
nohup "$PYTHON" -m uvicorn app.main:app --host 0.0.0.0 --port 8021 > "$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"
sleep 3

if kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "  服务启动成功 (PID: $(cat "$PID_FILE"))"
else
    echo "  [错误] 启动失败，查看日志: $LOG_FILE"
    echo "----------------------------------------"
    tail -30 "$LOG_FILE"
    echo "----------------------------------------"
    exit 1
fi

echo ""
echo "============================================"
echo "  访问地址: http://localhost:8021/dashboard"
echo "  默认账号: admin / admin123"
echo "  停止服务: bash deploy/stop.sh"
echo "============================================"
