#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -f ".venv/bin/python" ]; then
  echo "[RigAudit] 首次启动，正在创建 Python 虚拟环境并安装依赖..."
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi

echo "[RigAudit] 服务已启动：http://127.0.0.1:8000"
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
