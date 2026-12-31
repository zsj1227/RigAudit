@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [RigAudit] 首次启动，正在创建 Python 虚拟环境并安装依赖...
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)

echo [RigAudit] 正在启动整机评估助手 Web 服务: http://127.0.0.1:8000
start "" http://127.0.0.1:8000
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
