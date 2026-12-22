#!/usr/bin/env bash
# AI 自媒体宣传部 · 一键安装（macOS / Linux）
# 用法：双击「安装.command」，或在终端执行 bash install.sh
set -e
cd "$(dirname "$0")"

echo ""
echo "=============================================="
echo "  AI 自媒体宣传部 · 安装自检"
echo "=============================================="

PY=""
for c in python3.12 python3.11 python3.10 python3 python; do
  if command -v "$c" >/dev/null 2>&1; then
    if "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
      PY="$c"
      break
    fi
  fi
done

if [ -z "$PY" ]; then
  echo "✗ 没找到 Python 3.9+。请先安装 Python（https://www.python.org/downloads/），再重跑本脚本。"
  exit 1
fi
echo "✓ Python：$($PY -V 2>&1)"

# 初始化数据目录（首次安装会生成空白数据结构，不含任何示例/他人数据）
"$PY" - <<'EOF'
from scripts.store import ensure_data_dir
ensure_data_dir()
EOF
echo "✓ 数据目录已就绪：./data（首次运行是空的，采集后才有数据）"

# 可选依赖自检
if command -v ego-browser >/dev/null 2>&1 || [ -x "$HOME/.local/bin/ego-browser" ] || [ -x "/opt/homebrew/bin/ego-browser" ] || [ -n "$EGO_BROWSER_BIN" ]; then
  echo "✓ Ego Lite（ego-browser）：已安装"
else
  echo "! Ego Lite（ego-browser）：未检测到 —— 采集功能需要它，装好后再启动即可（看板仍能打开）"
fi

if command -v lark-cli >/dev/null 2>&1 || [ -n "$LARK_CLI" ]; then
  echo "✓ 飞书 CLI（lark-cli）：已安装（妙记拆解可用）"
else
  echo "- 飞书 CLI（lark-cli）：未安装 —— 只影响「妙记拆解」，不影响采集与看板"
fi

if command -v ffmpeg >/dev/null 2>&1; then
  echo "✓ ffmpeg：已安装（音视频上传妙记前自动转码）"
else
  echo "- ffmpeg：未安装 —— 只影响本地上传 mp4/mov 进妙记，可后补"
fi

echo ""

# 判断是否已位于 Agent 技能目录
case "$(pwd)" in
  */.agents/skills/*|*/skills/ai-leadgen-workbench|*/.doubao/*skills*)
    echo "✓ 已在 Agent 技能目录：Agent 可以直接读 SKILL.md 并调用 scripts/leadgen.py"
    ;;
  *)
    echo "· 想让 Agent 直接调用它：把本目录复制/软链到 ~/.agents/skills/ai-leadgen-workbench"
    ;;
esac

echo ""
echo "安装完成。怎么用："
echo "  Agent 用：python3 scripts/leadgen.py status      # 看数据"
echo "           python3 scripts/leadgen.py collect accounts"
echo "  人看页面：双击「启动工作台.command」，或  bash start.sh"
echo ""
echo "详细说明见 README.md、SKILL.md 与 docs/ 目录。"
echo "数据默认存 ./data，可用 LEADGEN_DATA_DIR 指到别处。"
