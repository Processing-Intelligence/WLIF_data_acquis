#!/usr/bin/env bash
# 开发期重启后端脚本（手动 uvicorn 部署形态）
set -e
cd /home/wolif_ae012/zhuizhi/backend
OLDPID=$(ss -ltnp | grep ':8021' | sed -n 's/.*pid=\([0-9][0-9]*\).*/\1/p' | head -1)
if [ -n "$OLDPID" ]; then
  echo "killing old uvicorn pid=$OLDPID"
  kill "$OLDPID"
  sleep 2
fi
nohup python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8021 \
  > logs/uvicorn.log 2>&1 &
sleep 4
ss -ltnp | grep ':8021'
echo "restart done"
