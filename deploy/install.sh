#!/bin/bash
# ============================================================
# 追知工科智采平台 - 一键安装（极简版）
# 只需要 Python3，不需要 InfluxDB / Node.js
# ============================================================

set -e

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"

echo "============================================"
echo "  追知工科智采平台 - 环境安装"
echo "  项目目录: $PROJECT_DIR"
echo "============================================"

# 1. 系统依赖
echo ""
echo "[1/2] 安装系统依赖..."
sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-venv python3-dev build-essential

# 2. 后端 Python 环境
echo ""
echo "[2/2] 配置 Python 环境..."
cd "$BACKEND_DIR"
if [ ! -d "venv" ]; then
    python3 -m venv venv
fi
source venv/bin/activate
pip install --upgrade pip "setuptools<81" -i https://pypi.tuna.tsinghua.edu.cn/simple
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 创建数据目录
mkdir -p data

echo ""
echo "============================================"
echo "  安装完成！"
echo "============================================"
echo ""
echo "启动服务: bash deploy/start.sh"
echo "访问地址: http://localhost:8021/dashboard"
echo "默认账号: admin / admin123"
echo ""
