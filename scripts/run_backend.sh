#!/usr/bin/env bash
# 启动证阶后端（本地验收）。容器内由 backend/Dockerfile 的 CMD 启动，端口 13010。
# 注意：中文环境变量名经 env 透传，避免 bash 在 C locale 下展开中文参数名报错。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-$ROOT/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  PY="$(command -v python3)"
fi
PORT="${PORT:-13010}"
cd "$ROOT/backend"
exec env \
  "证明目录=$ROOT/proofs" \
  "LEMMASSTEP_PROOFS=$ROOT/proofs" \
  "收口耗时上限毫秒=8000" \
  "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT"
