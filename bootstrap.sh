#!/usr/bin/env bash
# AI 自媒体宣传部 · 环境引导脚本
#
# 用法：
#   bash bootstrap.sh          # 只体检，打印缺什么 + 对应命令（不改动系统）
#   bash bootstrap.sh --auto   # 能自动装的自动装（macOS 需已装 Homebrew，Linux 需 apt）
#
# 设计原则：能自动的自动装，不能自动的（Ego Lite 这种要人工扫码的 GUI 应用）说清楚下一步。
set -u
cd "$(dirname "$0")" || exit 1

AUTO=0
[ "${1:-}" = "--auto" ] && AUTO=1

ok=0; bad=0; warn=0
line() { printf '  %-22s %s\n' "$1" "$2"; }
have() { command -v "$1" >/dev/null 2>&1; }

echo ""
echo "=============================================="
echo "  AI 自媒体宣传部 · 环境引导"
echo "=============================================="
echo ""

# ---------- 1. Python ----------
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3 python; do
  if have "$c" && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done

if [ -n "$PY" ]; then
  line "Python" "✓ $($PY -V 2>&1)"
  ok=$((ok+1))
else
  line "Python" "✗ 缺少 3.9+（采集与看板必需）"
  bad=$((bad+1))
  if [ "$(uname -s)" = "Darwin" ]; then
    if have brew; then
      if [ "$AUTO" = "1" ]; then
        echo "    → 正在安装 Python（brew install python@3.12）..."
        brew install python@3.12 >/dev/null 2>&1 && PY=python3.12 && line "Python" "✓ 已安装"
      else
        echo "    → 运行： brew install python@3.12"
      fi
    else
      echo "    → 先装 Homebrew（https://brew.sh），或直接下载 https://www.python.org/downloads/"
    fi
  else
    echo "    → 运行： sudo apt-get install -y python3   （或你的发行版对应命令）"
  fi
fi

# ---------- 2. Ego Lite ----------
EGO=""
if have ego-browser; then EGO="$(command -v ego-browser)"
elif [ -x "$HOME/.local/bin/ego-browser" ]; then EGO="$HOME/.local/bin/ego-browser"
elif [ -n "${EGO_BROWSER_BIN:-}" ] && [ -x "${EGO_BROWSER_BIN}" ]; then EGO="$EGO_BROWSER_BIN"
fi

if [ -n "$EGO" ]; then
  line "Ego Lite" "✓ $EGO"
  ok=$((ok+1))
else
  line "Ego Lite" "✗ 未安装（采集必需；看板不受影响）"
  warn=$((warn+1))
  echo "    → 装 Ego Lite 桌面应用，首次打开完成引导后会自动注册 ego-browser 命令"
  echo "    → 装完若命令找不到，执行： export PATH=\"\$HOME/.local/bin:\$PATH\""
fi

# ---------- 3. ffmpeg ----------
if have ffmpeg; then
  line "ffmpeg" "✓ $(command -v ffmpeg)"
  ok=$((ok+1))
else
  line "ffmpeg" "- 未安装（可选：只影响把本地音视频送进妙记）"
  if [ "$AUTO" = "1" ] && have brew; then
    echo "    → 正在安装（brew install ffmpeg）..."
    brew install ffmpeg >/dev/null 2>&1 && line "ffmpeg" "✓ 已安装"
  elif have brew; then
    echo "    → 需要时运行： brew install ffmpeg"
  fi
fi

# ---------- 4. 飞书 CLI ----------
if have lark-cli || [ -n "${LARK_CLI:-}" ]; then
  line "飞书 CLI" "✓ 已安装（妙记拆解可用）"
  ok=$((ok+1))
else
  line "飞书 CLI" "- 未安装（可选：只影响妙记拆解）"
fi

# ---------- 5. 数据目录 ----------
DATA_DIR="${LEADGEN_DATA_DIR:-./data}"
mkdir -p "$DATA_DIR" 2>/dev/null && line "数据目录" "✓ $DATA_DIR 可写" && ok=$((ok+1)) || {
  line "数据目录" "✗ 不可写：$DATA_DIR"; bad=$((bad+1)); }

echo ""
if [ "$bad" -gt 0 ]; then
  echo "结论：还缺必需项，先解决上面的 ✗ 再继续。"
  exit 1
fi

if [ -n "$PY" ]; then
  echo "结论：基础环境就绪，执行安装："
  echo "  bash install.sh          # 当前 Python：$PY"
  echo ""
fi

echo "接下来的两步（必须人工做，脚本代替不了）："
echo "  1. 打开 Ego Lite，登录四个平台后台："
echo "     抖音 creator.douyin.com · 小红书 creator.xiaohongshu.com"
echo "     快手 cp.kuaishou.com · B站 member.bilibili.com"
echo "  2. 采集并确认：  python3 scripts/leadgen.py collect accounts"
echo ""
echo "任何一步报错，先看 .run/server.log，再跑  python3 检查环境.py"
echo ""
