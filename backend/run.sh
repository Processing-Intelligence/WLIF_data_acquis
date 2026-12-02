#!/bin/bash
# 追知工科智采平台 - 后端启动脚本（前台运行，用于调试）
cd "$(dirname "$0")"
# 创建数据目录
mkdir -p data
# 确定 Python 解释器（优先用 venv 绝对路径）
if [ -x "$(pwd)/venv/bin/python" ]; then
    PYTHON="$(pwd)/venv/bin/python"
else
    PYTHON="python3"
fi
echo "========================================"
echo "  追知工科智采平台 - 后端服务启动中"
echo "  地址: http://0.0.0.0:8021"
echo "  API文档: http://localhost:8021/docs"
echo "========================================"
exec "$PYTHON" -m uvicorn app.main:app --host 0.0.0.0 --port 8021 --workers 1
