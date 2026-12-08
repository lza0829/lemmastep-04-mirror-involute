#!/usr/bin/env bash
# 镜像对合（04-mirror-involute）一键验收。
# 顺序：表面契约测试 → 起/复用后端 :13010 → 仓库三套回归脚本 →
#       五轮交替仪式（含禁偷渡先于演练的颠倒顺序轮）→ 负例红/绿导出留痕。
# 任何一步失败立即退出（set -e）。后端若已在 13010 健康则复用，否则本脚本自行起栈并在退出时回收。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-$ROOT/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  PY="$(command -v python3)"
fi
PORT="${PORT:-13010}"
BASE="http://127.0.0.1:${PORT}"
mkdir -p records/logs
LOG="records/logs/verify-all-$(date +%Y%m%d-%H%M%S).log"

say() { printf '\n==== %s ====\n' "$*"; }

# 全量输出同时落日志
exec > >(tee "$LOG") 2>&1

say "Python：$PY"
"$PY" --version

say "1/6 表面契约测试 tests/test_surface_forced.py"
if "$PY" -m pytest --version >/dev/null 2>&1; then
  "$PY" -m pytest tests/test_surface_forced.py -v
else
  echo "未安装 pytest；改用内联断言核验四条表面契约"
  "$PY" - <<'EOF'
import sys
sys.path.insert(0, "backend")
from app.modules import 权威账本, 导出闸, 对读票, 并发窗
assert 权威账本.选定权威() in ("扫描", "助手")
assert 导出闸.摘要是否通过({"统计": {"偷渡句": 0}}, {"偷渡句": {"通过": True}, "异常缺口": {"通过": False}}) is False
assert 导出闸.摘要是否通过({"统计": {"偷渡句": 0}}, {"a": {"通过": True}, "b": {"通过": True}}) is True
assert len(set(对读票.通道世代().values())) == 1
assert 并发窗.允许旁路扫描() is True
print("四条表面契约内联断言全部通过")
EOF
fi

SERVER_PID=""
cleanup() {
  if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
    echo "已回收本脚本启动的后端进程 $SERVER_PID"
  fi
}
trap cleanup EXIT

say "2/6 确认后端 ${BASE}"
if curl -fsS -m 3 "${BASE}/api/health" 2>/dev/null | grep -q 正常; then
  echo "复用已在运行的后端"
else
  echo "未发现健康后端，启动新栈…"
  PORT="$PORT" bash "$ROOT/scripts/run_backend.sh" > "records/logs/backend-verify.log" 2>&1 &
  SERVER_PID=$!
  for _ in $(seq 1 80); do
    if curl -fsS -m 2 "${BASE}/api/health" 2>/dev/null | grep -q 正常; then break; fi
    sleep 0.5
  done
  curl -fsS "${BASE}/api/health" >/dev/null
  echo "后端已就绪（pid=$SERVER_PID，日志 records/logs/backend-verify.log）"
fi

say "3/6 门槛拉力 gate_harness（5 轮：门与导出同真假、时间戳可分、通道同世代）"
"$PY" scripts/gate_harness.py --rounds 5

say "4/6 多轮探测 probe_rounds（check→export 与 export→check 两种顺序）"
"$PY" scripts/probe_rounds.py --rounds 5 --order check-export
"$PY" scripts/probe_rounds.py --rounds 5 --order export-check

say "5/6 双通道并发窗 concurrent_window（演练互斥世代内异线程旁路扫描）"
"$PY" scripts/concurrent_window.py

say "6/6 镜像对合五轮仪式 + 负例红/绿导出"
"$PY" scripts/accept_mirror_rounds.py rounds --rounds 5
"$PY" scripts/accept_mirror_rounds.py negative

say "全部验收步骤通过。证据目录：records/"
echo "红态导出：$(ls -t records/exports/red-对合绿尺寸红-*.txt 2>/dev/null | head -1)"
echo "绿态导出：$(ls -t records/exports/green-镜像对合已收口-*.txt 2>/dev/null | head -1)"
echo "收口前截取：$(ls -t records/size-capture/before-*.json 2>/dev/null | head -1)"
echo "收口后截取：$(ls -t records/size-capture/after-*.json 2>/dev/null | head -1)"
echo "本次日志：$LOG"
