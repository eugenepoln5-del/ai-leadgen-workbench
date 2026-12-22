#!/usr/bin/env bash
# AI 自媒体宣传部 · 停止
set -e
cd "$(dirname "$0")"
PORT=8765
[ -f .run/port ] && PORT="$(cat .run/port)"
PIDS=""
command -v lsof >/dev/null 2>&1 && PIDS="$(lsof -ti :"$PORT" 2>/dev/null || true)"
if [ -z "$PIDS" ]; then
  echo "端口 $PORT 上没有运行中的服务。"
  exit 0
fi
echo "$PIDS" | xargs -r kill -9
echo "已停止端口 $PORT 上的工作台进程。"
