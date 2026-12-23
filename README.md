# AI 自媒体宣传部 v1.2.1

把你自己的抖音 / 小红书 / 快手 / B 站创作者后台数据、同行爆款、评论线索，收进一个**跑在本机浏览器里的工作台**。数据从平台真实抓取，不造假数；所有文件都存在本地 `data/` 目录，不上传任何服务器。

**六个模块**：账号总览与六维看板 · 同行爆款采集 · 账号对标 · 飞书妙记拆解 + 剪映 MCP · 评论采集与自动回复 · 全自动流水线。

**两种用法，同一份数据**：

| 用法 | 怎么用 | 适合 |
|---|---|---|
| Agent 用（推荐） | 把目录放进 `~/.agents/skills/ai-leadgen-workbench`，Agent 读 `SKILL.md` 后执行 `python3 scripts/leadgen.py …` | 在对话里说“采一批同行爆款”“看看数据”“生成今天复盘” |
| 人看页面 | `bash start.sh`，浏览器打开看板 | 看六维雷达、折线、多维表、爆款库 |

---

## 一、安装（3 分钟）

### 让 AI 自己装（最省事）

把 `docs/AI自动安装提示词.md` 里那段提示词整段发给客户的 AI，它会自己体检环境、装依赖、拉代码、起服务、验证采集，只在「装 Ego Lite」和「平台扫码登录」两步停下来找人。

### 作为 Agent Skill 安装（一条命令）

```bash
git clone https://github.com/<你的账号>/ai-leadgen-workbench.git ~/.agents/skills/ai-leadgen-workbench
cd ~/.agents/skills/ai-leadgen-workbench && bash install.sh
```

没有 git 就把 zip 解压到 `~/.agents/skills/ai-leadgen-workbench`，同样跑一次 `install.sh`。之后 Agent 会自己读 `SKILL.md`，你直接说需求即可。

### 当独立程序安装

### macOS / Linux

```bash
# 1. 进入目录
cd ai-leadgen-workbench

# 2. 安装自检（会创建 data 目录、检查依赖）
bash install.sh

# 3. 启动（自动挑空闲端口并打开浏览器）
bash start.sh
```

也可以直接双击 `安装.command`、再双击 `启动工作台.command`。

### Windows

双击 `start.bat`（需要先装 Python 3.9+ 且勾选 Add to PATH）。

### 启动后

浏览器会自动打开 `http://127.0.0.1:8765`。首页会出现「首次使用 · 3 步跑起来」引导卡，照着点即可。

```bash
bash stop.sh        # 停止服务
python3 检查环境.py  # 任何时候都能查依赖状态
```

---

## 二、依赖三档

| 依赖 | 是否必需 | 缺了会怎样 |
|---|---|---|
| Python 3.9+ | **必需** | 起不来。零第三方库，不需要 pip install |
| Ego Lite 浏览器（`ego-browser`） | **采集必需** | 看板能打开，但「采集」类按钮全部不可用 |
| 飞书 CLI（`lark-cli`） | 可选 | 只影响「妙记拆解」，采集与看板照常 |
| ffmpeg | 可选 | 只影响把本地 mp4/mov 送进妙记转写 |

依赖不在 PATH 里也能用，用环境变量指过去即可：

```bash
export EGO_BROWSER_BIN="/path/to/ego-browser"
export LARK_CLI="/path/to/lark-cli"
export PORT=8765          # 想固定端口
```

**采集前必须在 Ego Lite 里登录各平台**（登录态会被复用，不用每次扫码）：
抖音 `creator.douyin.com` · 小红书 `creator.xiaohongshu.com` · 快手 `cp.kuaishou.com` · B站 `member.bilibili.com`。

---

## 三、上手顺序（建议照这个走）

1. **采集四平台数据** → 首页「🔄 通过 Ego Lite 采集四平台数据」，约 1 分钟。没登录的平台会标「需登录」，不会填假数据。
2. **看六维看板** → 采集后自动出图：每平台一张雷达（六维）+ 一张折线，下面一张多维数据表。
3. **采同行爆款** → 「同行爆款采集」填一个行业关键词（如「AI获客」「同城引流」），勾平台，采完进爆款库。
4. **拆解爆款** → 爆款行点「妙记拆解」，或到「妙记拆解」页选妙记/给本地上传音视频，产出四段式口播稿。
5. **派发剪映** → 拆解稿一键填进剪映 MCP 任务队列，交给剪映执行。
6. **评论截流** → 「评论采集」抓指定视频评论或自己账号评论，AI 分级意向后防风控自动回复。

跑通一轮后，到「自动化流水线」把这些节点串成一键执行，并设每日定时。

---

## 四、目录结构

```
ai-leadgen-workbench/
├── server.py            零依赖本地服务（HTTP + SSE，默认只监听 127.0.0.1）
├── scripts/             采集、存储、复盘、妙记、剪映队列
├── web/                 前端（含 web/vendor/echarts.min.js，离线可用）
├── data/                你的全部数据（JSON，首次运行为空）
├── outputs/             导出物
├── docs/                快速上手 / 常见问题 / 飞书妙记接入
├── install.sh start.sh stop.sh start.bat 安装.command 启动工作台.command
└── 检查环境.py
```

---

## 五、几个必须知道的点

- **数据不出本机**：服务只绑 `127.0.0.1`，不对外开放；除了你自己配置的大模型 API 与飞书，没有任何外发。
- **指标分两套口径**：粉丝/获赞/关注是「累计」，播放是「近 7 日周期」，两者不互相换算；派生比率（获赞粉丝比、播放粉丝比）在表里注明含义。
- **雷达图是相对值**：四平台同一维度按 `100×ln(1+x)/ln(1+最大值)` 归一化到 0–100，所以形状可比、绝对值不可比；原始数字看下面的多维表。
- **折线图数据源分两种**：有爆款样本的平台画「内容势能曲线」（爆款按点赞降序），没有的画「采集快照」；跨日多次采集后才会出现真趋势。
- **不会伪造**：未登录平台显示「—」和「需登录」，0 值快照会被剔除，不用空图充数。

---

## 六、出问题先看这里

- 打不开页面 / 端口占用 → `bash stop.sh` 后重跑 `bash start.sh`（会自动换端口）
- 按钮点了没反应 → 看右侧「实时日志」；仍不行就看终端输出
- 采集到 0 条 → 大概率是平台未登录或触发了验证码，先在 Ego Lite 里手动打开该平台确认
- 更多见 `docs/常见问题.md`

版本：见 `VERSION`。第三方组件与许可见 `THIRD-PARTY.md`、`LICENSE`。
