#!/usr/bin/env bash
# AI 自媒体宣传部 · 启动
set -e
cd "$(dirname "$0")"

PY=""
for c in python3.12 python3.11 python3.10 python3 python; do
  command -v "$c" >/dev/null 2>&1 && PY="$c" && break
done
[ -z "$PY" ] && { echo "未找到 Python 3.9+，请先运行 install.sh"; exit 1; }

WANT_PORT="${PORT:-8765}"
PORT_ACTUAL=$("$PY" - "$WANT_PORT" <<'PY'
import socket, sys
start = int(sys.argv[1])
for p in range(start, start + 20):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", p))
        s.close()
        print(p)
        break
    except OSError:
        s.close()
else:
    print(start)
PY
)

mkdir -p .run logs
echo "$PORT_ACTUAL" > .run/port

if [ "$PORT_ACTUAL" != "$WANT_PORT" ]; then
  echo "端口 $WANT_PORT 被占用，已自动改用 $PORT_ACTUAL"
fi
echo "=============================================="
echo "  AI 自媒体宣传部已启动"
echo "  地址：http://127.0.0.1:$PORT_ACTUAL"
echo "  停止：在本窗口按 Ctrl+C（或运行 bash stop.sh）"
echo "=============================================="

exec "$PY" server.py --port "$PORT_ACTUAL" --open
