# 让 AI 自己把它装好（可直接粘贴的提示词）

把下面**整段**发给客户的豆包（或任何能执行命令的 AI Agent），它会自己检查环境、装依赖、拉代码、起服务、验证，只在必须人工的两步（Ego Lite 安装、平台扫码登录）停下来找他。

---

## 完整版提示词

```text
你的任务：在这台电脑上安装并验证「AI 自媒体宣传部」，装完能采集真实数据为止。
你可以执行 shell 命令、读取文件、打开浏览器。全程真实执行，不允许编造任何结果。

【项目地址】
GitHub：https://github.com/eugenepoln5-del/ai-leadgen-workbench
国内镜像（GitHub 拉不动时用）：https://gitee.com/<待填>/ai-leadgen-workbench

【第一步：环境体检】
执行：uname -s ; python3 -V
判断 Python 是否 >= 3.9。
- 不满足时：macOS 先确认有 brew（brew -v），没有就引导用户装 https://brew.sh，
  然后 brew install python@3.12；Linux 用 sudo apt-get install -y python3。
- 不要用 conda、不要装第三方 Python 包，这个项目零依赖，只需要标准库。

【第二步：拿到代码】
优先：git clone https://github.com/eugenepoln5-del/ai-leadgen-workbench.git ~/.agents/skills/ai-leadgen-workbench
GitHub 拉不动（超时/连接被拒）时换镜像克隆；两个都不行就让用户下载 zip 解压到
~/.agents/skills/ai-leadgen-workbench。
不要用任何内网穿透、临时隧道、反向代理工具。

【第三步：环境引导 + 安装】
cd ~/.agents/skills/ai-leadgen-workbench
bash bootstrap.sh --auto     # 自动装能装的（Python/ffmpeg），打印缺什么
bash install.sh              # 必须跑完且看到全部 ✓
install.sh 如果报缺 Python，回到第一步，不要跳过。

【第四步：起服务并验证】
bash start.sh                # 会自动挑空闲端口
然后执行：curl -s http://127.0.0.1:8765/api/health
必须看到 "ok": true。
若不是 8765（端口被占），执行 python3 scripts/leadgen.py url 拿真实地址。
健康检查里的 deps 四项：python 必须为 true；ego_browser 为 false 时说明 Ego 没装好；
lark_cli / ffmpeg 为 false 只影响妙记与转码，不阻塞采集。

【第五步：Ego Lite（必须人工）】
执行 command -v ego-browser。
- 找到了：跳到第六步。
- 没找到：请用户安装 Ego Lite 桌面应用并完成首次打开的引导（引导会自动注册
  ego-browser 命令）。装完如果命令仍找不到，让用户执行：
  export PATH="$HOME/.local/bin:$PATH"
  然后再 command -v ego-browser 确认。这一步不要替用户编造路径。

【第六步：登录四个平台（必须人工）】
告诉用户在 Ego Lite 里依次登录并保持登录态（登录一次即可，之后复用）：
抖音 creator.douyin.com / 小红书 creator.xiaohongshu.com /
快手 cp.kuaishou.com / B站 member.bilibili.com
不要试图用脚本代替扫码。用户说登录完成后继续。

【第七步：真实采集验证】
执行：python3 scripts/leadgen.py collect accounts
它会跟到任务结束并打印每个平台的结果。逐个平台汇报：
- 打印 "✓ [平台] 累计：粉丝 X / 获赞 Y；周期：播放 Z" = 成功，把数字原样报出来
- 打印 "需要登录" = 该平台没登录，让用户去 Ego Lite 登录后重跑，不要说成功
全部平台都跑完后，执行 python3 scripts/leadgen.py status 复核一遍。

【第八步：可选能力（缺了不影响主流程）】
- 妙记拆解：需要机器上有 lark-cli 且已登录飞书，没有就告知"该功能暂不可用"
- 剪映剪辑：需要宿主环境接了剪映 MCP，没有就告知"该功能暂不可用"

【汇报格式】
1. 环境：Python 版本、Ego Lite 是否就绪、服务地址
2. 采集：每个平台一行（成功/需登录/失败+原因），成功的带真实数字
3. 下一步：告诉用户打开 <服务地址> 看六维看板；要继续采爆款就说
   "帮我采一批同行爆款，关键词是 XXX"

【红线】
- 不许编造任何数据、平台状态或命令输出；以命令真实输出为准
- 不许改 data/*.json 的结构，不许往仓库里提交 data 目录
- 采集失败先看 .run/server.log，再跑 python3 检查环境.py，仍不行就把原始报错贴出来
- 平台改版导致选择器失效时，如实说"采集失效，需要更新版本"，不要用假数据兜底
- 不要重复采集同一平台超过 2 次/小时，避免触发平台风控
```

---

## 短版提示词（只需要一句话时）

```text
帮我装好这个项目：https://github.com/eugenepoln5-del/ai-leadgen-workbench
装到 ~/.agents/skills/ai-leadgen-workbench，依次执行 bash bootstrap.sh --auto、
bash install.sh、bash start.sh，然后用 curl http://127.0.0.1:8765/api/health 验证 ok=true。
缺 Python 就用 brew 装；Ego Lite 需要我手动装和登录，你告诉我什么时候该我操作。
装完跑 python3 scripts/leadgen.py collect accounts 真实采集一次，把每个平台的结果原样报给我。
不许编数据，采集失败就贴报错。
```

---

## AI 可能卡住的四个地方（提前知道就不慌）

| 现象 | 真实原因 | 处理 |
|---|---|---|
| `git clone` 卡住 / `Connection timed out` | 国内直连 GitHub 443 不通 | 换 Gitee 镜像或 zip 解压，不要试图翻墙或开隧道 |
| `install.sh` 提示没 Python | macOS 未装或 PATH 未生效 | `brew install python@3.12`，或装 python.org 版本 |
| `command -v ego-browser` 找不到 | Ego Lite 装了但没做首次引导，或 `~/.local/bin` 不在 PATH | 打开一次 Ego Lite 完成引导，`export PATH="$HOME/.local/bin:$PATH"` |
| `/api/health` 的 `ego_browser: false` | 同上，服务找不到 ego 命令 | 用 `EGO_BROWSER_BIN=/绝对路径/ego-browser` 启动，或把 PATH 修好 |

---

## 为什么不能把 Python 一起打包

| 方案 | 可行性 | 说明 |
|---|---|---|
| 打包 Python 运行时（PyInstaller 单文件） | 能做，但成本高 | macOS 要签名+公证，否则 Gatekeeper 直接拦；Windows 与 Mac 得各自打一份，每次更新都要重打 |
| 内置便携 Python（python-build-standalone） | 能做 | 包体 +50~80 MB，启动脚本要指向内置解释器，收益是用户彻底不用装 Python |
| 当前方案：零第三方库 + 引导安装 | **已采用** | 只要系统有 Python 3.9+（macOS 12 以上一般自带），不需要 pip 装任何东西 |

结论：现在这版是"零依赖"，唯一的门槛是系统 Python。如果客户群体里有大量完全不会用终端的，再考虑做便携版。
