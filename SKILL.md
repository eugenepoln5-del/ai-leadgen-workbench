---
name: ai-leadgen-workbench
description: AI 自媒体宣传部。采集抖音/小红书/快手/B站四个平台的账号真实数据并做每日复盘、按关键词抓同行爆款、监控对标博主、把飞书妙记（或本地音视频/逐字稿）拆解成可复用的口播脚本、采集评论区线索并按防风控策略回复，最后把待剪任务排进剪映 MCP 队列。用户说“看看宣传部数据”“采集四平台账号”“采一批同行爆款”“拆解这条妙记”“生成今天复盘”“跑一遍内容流水线”时使用。
license: MIT
metadata:
  version: "1.2.0"
  category: content-ops
  requires:
    - ego-browser
  optional:
    - lark-cli
    - ffmpeg
---

# AI 自媒体宣传部

一个跑在本机的自媒体内容运营部：**采集 → 拆解 → 生成 → 分发 → 复盘**。数据全部来自平台真实页面，本地 JSON 持久化，不上传任何服务器。

- **Agent 入口**：`python3 scripts/leadgen.py <命令>`（见第 2 节）
- **人看入口**：`python3 scripts/leadgen.py start` 后浏览器打开 `http://127.0.0.1:8765/`，六维雷达、折线、多维表、爆款库都在页面里

## 1. 使用前确认（只做一次）

1. **Ego Lite 已安装**：`ego-browser --version`。装在非 PATH 目录时用 `EGO_BROWSER_BIN` 指定绝对路径。
2. **四个平台已在 Ego Lite 里登录**：抖音创作者中心、小红书创作服务平台、快手创作者服务平台、B站创作中心。没登录的平台会返回 `needs_login`，不会造假数。
3. **可选能力**：`lark-cli`（飞书妙记拆解）、`ffmpeg`（本地音视频转码）。缺任何一个只影响对应功能，采集和看板照常。
4. 不确定环境行不行，先跑 `python3 检查环境.py`。

## 2. 命令速查（Agent 直接执行）

```bash
# 起服务 / 看地址 / 停服务
python3 scripts/leadgen.py start            # 自动挑空闲端口，打印地址
python3 scripts/leadgen.py url
python3 scripts/leadgen.py stop

# 数据摘要（四平台粉丝/获赞/近7日播放 + 库内条数）
python3 scripts/leadgen.py status

# 采集
python3 scripts/leadgen.py collect accounts                     # 四平台账号数据
python3 scripts/leadgen.py collect accounts --platforms douyin,xiaohongshu
python3 scripts/leadgen.py collect viral --keyword "AI数字人" --platforms douyin,xiaohongshu --limit 20
python3 scripts/leadgen.py collect competitor --platform douyin --target "<主页链接或昵称>"
python3 scripts/leadgen.py collect comments --mode mine --platform douyin --max-count 30
python3 scripts/leadgen.py collect comments --mode video --platform douyin --video-url "<视频链接>"

# 拆解与复盘
python3 scripts/leadgen.py minutes --url "<飞书妙记链接>"
python3 scripts/leadgen.py minutes --file "/绝对路径/口播.mp4"
python3 scripts/leadgen.py minutes --text "<逐字稿原文>"
python3 scripts/leadgen.py review

# 导出与流水线
python3 scripts/leadgen.py export viral --out viral.csv
python3 scripts/leadgen.py pipeline
```

约定：

- 采集/拆解/复盘都是异步任务，命令会**跟到任务结束**并打印执行日志；默认超时 600 秒（拆解 900、流水线 1800），可用 `--timeout` 调整。
- 输出里的 `needs_login` 表示该平台没在 Ego Lite 登录：先请用户登录再重跑，不要编造数据。
- 拿不到数据时，先 `python3 检查环境.py`，再看 `.run/server.log`。

## 3. 数据在哪

| 内容 | 位置 |
|---|---|
| 平台账号快照 | `data/accounts.json`（`cumulative` 累计 / `period` 周期两套口径） |
| 历史快照 | `data/accounts_history.json` |
| 同行爆款库 | `data/viral_videos.json` |
| 对标博主 | `data/competitors.json` |
| 妙记拆解脚本 | `data/scripts.json` |
| 评论线索 | `data/comments.json` |
| 剪辑队列 | `data/jianying_queue.json` |
| 每日复盘 | `data/reviews.json` |

装到 Agent Skill 目录后若该目录只读，用环境变量把数据搬走：

```bash
export LEADGEN_DATA_DIR="$HOME/Library/Application Support/ai-media-dept/data"
```

## 4. 口径（回答数据问题时必须照这个说）

- **累计 vs 周期**：粉丝数、获赞是**累计值**；播放量是**平台周期值**（通常近 7 日），两者不能相加，也不能混算增长率。
- **获赞粉丝比** = 获赞 ÷ 粉丝，是倍数不是百分比。
- **播放粉丝比** = 近 7 日播放 ÷ 粉丝。
- **六维归一化**：`100 × ln(1+x) / ln(1+平台内最大值)`，0–100；四平台同坐标可直接比形状，抖音常顶格是因为它是量级基准。
- 复盘去重按「日期 + 平台」，同一天重复点只会覆盖不会叠加。

## 5. 页面按钮对应的接口

| 模块 | 接口 | 真实动作 |
|---|---|---|
| 账号总览采集 | `POST /api/collect/accounts` | Ego Lite 读四平台创作者后台真实数据并写快照 |
| 每日自动复盘 | `POST /api/review/generate` | 对比快照、爆款库、评论转化与剪辑产出生成复盘 |
| 同行爆款采集 | `POST /api/collect/viral` | 按关键词抓爆款列表并算爆款系数 |
| 账号对标监控 | `POST /api/collect/competitor` | 抓对标博主资料与近期作品 |
| 飞书妙记拆解 | `POST /api/feishu/deconstruct` | 妙记链接 / 音视频 / 原文 → 按「钩子/痛点/干货/CTA」拆解并改写 |
| 评论采集 | `POST /api/collect/comments` | 「指定视频」或「自己账号」两种模式，自动识别高意向线索 |
| EGO 自动回复 | `POST /api/reply/send` | 按防风控随机延迟与每小时限流发送审核通过的回复 |
| 剪映 MCP 队列 | `POST /api/jianying/enqueue` | 生成任务单写 `data/jianying_queue.json` 等宿主派发 |
| 自动化流水线 | `POST /api/pipeline/run` | 账号 → 爆款/对标 → 妙记拆解 → 评论 → 回复 → 复盘 |

## 6. 剪映 MCP 队列规范

用户说“把这些任务交给剪映剪”时：

1. 读 `data/jianying_queue.json`，筛 `status == "queued"`。
2. 在「本地电脑」环境下按剪映 MCP 规范派发：口播/混剪/字幕包装走 `create_and_submit_task`（`kind: "editor"`、`skillVersion: "1.0.0"`，传 `user_request`、本地绝对路径 `attachments`、`creative_suggestions`）；动画/大片/画布走 `kind: "hub"`。
3. 拿到 `taskId` / `projectId` 立刻回写：

   ```bash
   curl -s -X POST http://127.0.0.1:8765/api/jianying/update \
     -H "Content-Type: application/json" \
     -d '{"id":"<queue_item_id>","status":"running","jianying_task_id":"<taskId>","project_id":"<projectId>"}'
   ```

4. 按 `heartbeat.pollAfterMs` 轮询 `get_task` 到终态，再回写 `status: "completed"`；页面会自动刷新。

## 7. 可选大模型增强

默认所有意向分级、脚本拆解、每日复盘都用内置本地确定性引擎，零 Key 就能跑。用户在「系统设置」填了 OpenAI 兼容 API（豆包 Ark / DeepSeek / OpenAI）后，会自动用大模型生成更深的改写、更拟人的回复和更有洞察的复盘。

## 8. 边界

- 平台视频的 `<video>.src` 是 `blob:`，抓不到直接下载地址 —— 妙记拆解只能用「已有妙记 / 本地文件 / 粘贴原文」三条路。
- 采集依赖用户已登录的浏览器会话，不代替人扫码，也不绕过任何风控。
- 页面是给人看的；批量、定时、串联动作走 `scripts/leadgen.py`。
