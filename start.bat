@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo 未找到 Python，请先安装 Python 3.9+ 并勾选 Add to PATH
  pause
  exit /b 1
)
echo 启动 AI 自媒体宣传部，浏览器将自动打开 http://127.0.0.1:8765
python server.py --port 8765 --open
pause
