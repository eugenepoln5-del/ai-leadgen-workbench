/* Real-data frontend controller for AI LeadGen Workbench */

const state = {
  data: null,
  currentView: "overview",
  commentMode: "video",
  commentFilter: "all",
  selectedCommentIds: new Set(),
  vizCharts: {},
  vizSig: "",
  health: null,
};

const VIEW_META = {
  overview: {
    title: "账号总览 & 每日复盘",
    sub: "通过 Ego Lite 自动采集抖音、小红书、快手、B站真实账号数据并每日复盘",
  },
  viral: {
    title: "同行爆款采集",
    sub: "输入行业关键词，通过 Ego Lite 实时抓取四平台同行爆款并一键流转拆解与截流",
  },
  competitor: {
    title: "账号对标",
    sub: "指定对标博主主页或昵称，持续采集其近期爆款作品与内容规律",
  },
  studio: {
    title: "飞书妙记拆解 & 剪映 MCP 自动剪辑",
    sub: "Ego Lite 提取飞书妙记逐字稿 → 结构化改写口播稿 → 派发剪映 MCP 多轨/画布剪辑",
  },
  comments: {
    title: "评论采集 & EGO 自动回复",
    sub: "支持指定视频评论截流或只采自己账号评论，AI 分级意向后防风控自动回复",
  },
  automation: {
    title: "自动化流水线 & 系统设置",
    sub: "串联采集、拆解、剪映 MCP、自动回复与每日定时复盘",
  },
};

function $(id) {
  return document.getElementById(id);
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtNum(n) {
  const num = Number(n || 0);
  if (num >= 10000) return (num / 10000).toFixed(1) + "万";
  return num.toLocaleString("zh-CN");
}

function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.remove("show"), 2800);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(json.error || `请求失败 (${res.status})`);
  }
  return json;
}

function switchView(view) {
  state.currentView = view;
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === view);
  });
  document.querySelectorAll(".view-section").forEach((s) => {
    s.classList.toggle("active", s.id === `view-${view}`);
  });
  const meta = VIEW_META[view] || VIEW_META.overview;
  $("viewTitle").textContent = meta.title;
  $("viewSubtitle").textContent = meta.sub;
  if (view === "overview") setTimeout(() => resizeVizCharts(), 60);
}

function appendLog(entry) {
  const list = $("logList");
  const div = document.createElement("div");
  div.className = `log-item ${entry.level || "info"}`;
  div.innerHTML = `<span class="log-time">${esc(entry.time || "")}</span>${esc(entry.message || "")}`;
  list.appendChild(div);
  list.scrollTop = list.scrollHeight;
  while (list.children.length > 120) {
    list.removeChild(list.firstChild);
  }
}

const TASK_BUTTONS = {
  collect_accounts: "btnCollectAccounts",
  collect_viral: "btnCollectViral",
  collect_competitor: "btnCollectCompetitor",
  feishu_deconstruct: "btnFeishuDeconstruct",
  collect_comments: "btnCollectComments",
  send_replies: "btnSendReplies",
  full_pipeline: "btnRunPipelineNow",
  scheduled_pipeline: "btnQuickPipeline",
};

function setBtnBusy(id, busy, hint) {
  const el = id && $(id);
  if (!el) return;
  if (busy) {
    if (!el.dataset.label) el.dataset.label = el.textContent.trim();
    el.disabled = true;
    el.dataset.busy = "1";
    el.textContent = hint || "执行中…（Ego Lite 正在抓取，约 1 分钟）";
  } else {
    el.disabled = false;
    delete el.dataset.busy;
    if (el.dataset.label) el.textContent = el.dataset.label;
  }
}

function syncRunningTasks(tasks) {
  const running = new Set((tasks || []).filter((t) => t && t.status === "running").map((t) => t.key));
  Object.entries(TASK_BUTTONS).forEach(([key, id]) => {
    const el = $(id);
    if (!el) return;
    if (running.has(key) && !el.dataset.busy) setBtnBusy(id, true);
    if (!running.has(key) && el.dataset.busy) setBtnBusy(id, false);
  });
}

function connectSSE() {
  const es = new EventSource("/api/events");
  es.onopen = () => {
    $("sseBadge").textContent = "实时连接";
    $("sseBadge").className = "pill pill-ok";
  };
  es.onerror = () => {
    $("sseBadge").textContent = "重连中";
    $("sseBadge").className = "pill pill-warn";
  };
  es.addEventListener("log", (ev) => {
    try {
      appendLog(JSON.parse(ev.data));
    } catch {}
  });
  es.addEventListener("state", () => {
    loadState();
  });
  es.addEventListener("task", (ev) => {
    let t = {};
    try { t = JSON.parse(ev.data); } catch { return; }
    const id = TASK_BUTTONS[t.key];
    if (t.status === "running") {
      setBtnBusy(id, true);
      $("appShell").classList.remove("log-collapsed");
    } else {
      setBtnBusy(id, false);
      if (t.status === "done") {
        const added = typeof t.result_size === "number" ? t.result_size : null;
        if (added === null) toast(`✓ ${t.label} 已完成`);
        else if (added > 0) toast(`✓ ${t.label} 已完成，新增 ${added} 条`);
        else toast(`⚠ ${t.label} 已完成，但新增 0 条，请看右侧日志原因`);
      }
      else if (t.status === "error") toast(`✗ ${t.label} 失败：${t.error || "未知错误"}`);
      loadState();
    }
  });
}

async function loadState() {
  try {
    const data = await api("/api/state");
    state.data = data;
    renderAll();
    loadHealth().then(() => renderFirstRun(state.data));
  } catch (err) {
    toast("加载状态失败：" + err.message);
  }
}

function renderAll() {
  const d = state.data;
  if (!d) return;

  syncRunningTasks(d.running_tasks);

  // Ego status
  const egoOk = d.ego && d.ego.installed;
  $("egoDot").className = "dot " + (egoOk ? "ok" : "err");
  $("egoStatusText").textContent = egoOk ? "Ego Lite 已就绪" : "未检测到 Ego Lite";

  // Badges
  const platforms = d.accounts?.platforms || {};
  const okPlatforms = Object.values(platforms).filter((p) => p.status === "ok").length;
  $("badgeAccounts").textContent = `${okPlatforms}/4`;
  $("badgeViral").textContent = String((d.viral_videos || []).length);
  $("badgeCompetitor").textContent = String((d.competitors || []).length);
  $("badgeJianying").textContent = String((d.scripts || []).length);

  $("badgeComments").textContent = String((d.comments || []).length);
  $("badgeSchedule").textContent = d.settings?.pipeline_schedule?.enabled ? "开" : "关";

  renderOverview(d);
  renderFirstRun(d);
  renderViral(d);
  renderCompetitors(d);
  renderStudio(d);
  renderComments(d);
  renderSettings(d);
}

/* ================= 账号六维可视化：雷达 + 折线 + 多维表 ================= */

const PLAT_VIZ = [
  { key: "douyin", name: "抖音", color: "#FE2C55", lineKind: "viral" },
  { key: "xiaohongshu", name: "小红书", color: "#FF2442", lineKind: "viral" },
  { key: "bilibili", name: "B站", color: "#00A1D6", lineKind: "snapshot" },
  { key: "kuaishou", name: "快手", color: "#FF7A00", lineKind: "none" },
];

const RADAR_DIMS = [
  { key: "followers", label: "粉丝规模", desc: "累计粉丝数" },
  { key: "likes", label: "获赞总量", desc: "累计获赞" },
  { key: "periodViews", label: "近7日播放", desc: "周期口径（非累计）" },
  { key: "likeRatio", label: "获赞粉丝比", desc: "获赞 ÷ 粉丝，单粉互动强度" },
  { key: "viewRatio", label: "播放粉丝比", desc: "近7日播放 ÷ 粉丝，内容破圈力" },
  { key: "viralCount", label: "爆款储备", desc: "已采集同行爆款条数" },
];

function hexA(hex, alpha) {
  const h = String(hex).replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function buildVizModel(d) {
  const platforms = d.accounts?.platforms || {};
  const viral = d.viral_videos || [];
  const history = d.accounts_history || [];
  const raw = {};

  PLAT_VIZ.forEach(({ key }) => {
    const p = platforms[key] || {};
    const ok = p.status === "ok";
    const cum = p.cumulative || {};
    const pd = p.period || {};
    const followers = ok ? Number(cum.followers ?? 0) : 0;
    const likes = ok ? Number(cum.likes ?? 0) : 0;
    const periodViews = ok ? Number(pd.views ?? 0) : 0;
    raw[key] = {
      ok,
      status: p.status || "unknown",
      account: ok ? (p.nickname || p.name || "") : "",
      followers,
      likes,
      following: ok ? (cum.following ?? null) : null,
      periodViews,
      likeRatio: followers > 0 ? likes / followers : 0,
      viewRatio: followers > 0 ? periodViews / followers : 0,
      viralCount: viral.filter((v) => v.platform === key).length,
      periodDays: pd.days || 7,
      periodStart: pd.start || "",
      periodEnd: pd.end || "",
      note: p.note || "",
    };
  });

  const maxima = {};
  RADAR_DIMS.forEach((dim) => {
    maxima[dim.key] = PLAT_VIZ.reduce((m, p) => Math.max(m, Number(raw[p.key][dim.key]) || 0), 0);
  });

  const score = {};
  PLAT_VIZ.forEach((p) => {
    score[p.key] = RADAR_DIMS.map((dim) => {
      const mx = maxima[dim.key];
      const val = Number(raw[p.key][dim.key]) || 0;
      if (!mx) return 0;
      return Math.round((100 * Math.log(1 + val)) / Math.log(1 + mx) * 10) / 10;
    });
  });

  // 折线数据：爆款势能曲线 / 采集快照
  const lines = {};
  PLAT_VIZ.forEach((p) => {
    if (p.lineKind === "viral") {
      const rows = viral
        .filter((v) => v.platform === p.key)
        .sort((a, b) => Number(b.likes || 0) - Number(a.likes || 0))
        .slice(0, 12);
      lines[p.key] = {
        kind: "viral",
        labels: rows.map((_, i) => `Top${i + 1}`),
        values: rows.map((r) => Number(r.likes || 0)),
        titles: rows.map((r) => r.title || ""),
        total: viral.filter((v) => v.platform === p.key).length,
      };
    } else if (p.lineKind === "snapshot") {
      const rows = history
        .map((h) => {
          const v = (h.platforms || {})[p.key] || {};
          return { t: h.captured_at || h.date || "", f: v.followers };
        })
        .filter((r) => Number(r.f) > 0);
      lines[p.key] = {
        kind: "snapshot",
        labels: rows.map((r) => String(r.t).slice(5, 16)),
        values: rows.map((r) => Number(r.f || 0)),
        titles: rows.map(() => "粉丝数快照"),
        total: rows.length,
      };
    } else {
      lines[p.key] = { kind: "none", labels: [], values: [], titles: [], total: 0 };
    }
  });

  return { raw, maxima, score, lines, historyCount: history.length };
}

function disposeVizCharts() {
  Object.values(state.vizCharts || {}).forEach((c) => {
    try { c.dispose(); } catch {}
  });
  state.vizCharts = {};
}

function resizeVizCharts() {
  Object.values(state.vizCharts || {}).forEach((c) => {
    try { c.resize(); } catch {}
  });
}

function vizStatusPill(st) {
  if (st === "ok") return `<span class="pill pill-ok">已采集</span>`;
  if (st === "needs_login") return `<span class="pill pill-warn">需登录</span>`;
  if (st === "error") return `<span class="pill pill-err">异常</span>`;
  return `<span class="pill">未采集</span>`;
}

function vizRadarHint(p, model) {
  const full = model.score[p.key].filter((v) => v >= 99.9).length;
  if (full >= 4) return "（该平台在多数维度即四平台最大值，雷达接近满格属正常，它就是对比基准）";
  return "";
}

function vizLineNote(p, model) {
  const r = model.raw[p.key];
  const ln = model.lines[p.key];
  if (p.key === "kuaishou") return "未登录快手创作者后台，六维与折线待登录后生成（不画空图充数）。";
  if (ln.kind === "viral" && ln.total) {
    return `内容势能曲线：该平台已采集 ${ln.total} 条同行爆款，Top1 ${fmtNum(ln.values[0])} 赞 → Top${ln.values.length} ${fmtNum(ln.values[ln.values.length - 1])} 赞。`;
  }
  if (ln.kind === "snapshot" && ln.total) {
    return `该平台暂无可用爆款样本，折线改用 ${ln.total} 次有效快照的粉丝数（0 值快照已剔除，避免假跳变）；跨日采集后即为真实趋势。`;
  }
  return "暂无可用数据，先跑一次采集。";
}

function radarOption(p, model) {
  return {
    animationDuration: 700,
    tooltip: {
      trigger: "item",
      backgroundColor: "rgba(255,255,255,.96)",
      borderColor: "rgba(15,23,42,.08)",
      textStyle: { color: "#1d1d1f", fontSize: 12 },
      formatter: () => {
        const items = RADAR_DIMS.map(
          (dim, i) => `${dim.label} <b>${model.score[p.key][i]}</b> <span style="color:#868b98">(${dim.desc})</span>`
        ).join("<br/>");
        return `<b>${p.name} · 六维得分 0–100</b><br/>${items}`;
      },
    },
    radar: {
      indicator: RADAR_DIMS.map((dim) => ({ name: dim.label, max: 100 })),
      radius: "52%",
      center: ["50%", "53%"],
      splitNumber: 4,
      axisName: { color: "#5b6472", fontSize: 10, lineHeight: 13 },
      splitLine: { lineStyle: { color: "rgba(15,23,42,.10)" } },
      splitArea: { areaStyle: { color: ["rgba(0,113,227,.018)", "rgba(0,113,227,.05)"] } },
      axisLine: { lineStyle: { color: "rgba(15,23,42,.12)" } },
    },
    series: [
      {
        type: "radar",
        symbol: "circle",
        symbolSize: 5,
        lineStyle: { width: 2, color: p.color },
        itemStyle: { color: p.color },
        areaStyle: { color: hexA(p.color, 0.16) },
        data: [{ value: model.score[p.key], name: p.name }],
      },
    ],
  };
}

function lineOption(p, model) {
  const ln = model.lines[p.key];
  return {
    animationDuration: 700,
    grid: { left: 46, right: 16, top: 24, bottom: 28 },
    tooltip: {
      trigger: "axis",
      backgroundColor: "rgba(255,255,255,.96)",
      borderColor: "rgba(15,23,42,.08)",
      textStyle: { color: "#1d1d1f", fontSize: 12 },
      formatter: (ps) => {
        const i = ps[0].dataIndex;
        const title = ln.titles[i] ? `${esc(ln.titles[i])}<br/>` : "";
        return `${ln.labels[i]}<br/>${title}<b>${fmtNum(ln.values[i])}</b>${ln.kind === "viral" ? " 赞" : " 粉丝"}`;
      },
    },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: ln.labels,
      axisLabel: { color: "#8b93a1", fontSize: 10, hideOverlap: true },
      axisLine: { lineStyle: { color: "rgba(15,23,42,.12)" } },
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      axisLabel: {
        color: "#8b93a1",
        fontSize: 10,
        formatter: (v) => (v >= 10000 ? (v / 10000).toFixed(1) + "万" : v),
      },
      splitLine: { lineStyle: { color: "rgba(15,23,42,.07)", type: "dashed" } },
    },
    series: [
      {
        type: "line",
        smooth: true,
        symbol: "circle",
        symbolSize: 6,
        data: ln.values,
        lineStyle: { width: 2.4, color: p.color },
        itemStyle: { color: p.color, borderColor: "#fff", borderWidth: 1.5 },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: hexA(p.color, 0.26) },
            { offset: 1, color: hexA(p.color, 0.01) },
          ]),
        },
      },
    ],
  };
}

function renderDimTable(model) {
  const cell = (v, formatter) =>
    v === null || v === undefined || v === "" ? `<td class="dim-muted">—</td>` : `<td>${formatter ? formatter(v) : fmtNum(v)}</td>`;
  const rows = PLAT_VIZ.map((p) => {
    const r = model.raw[p.key];
    const ok = r.ok;
    const ratio = (v) => (ok && v ? Number(v).toFixed(2) : null);
    return `<tr>
      <td class="dim-left dim-strong" style="color:${p.color}">${p.name}</td>
      <td class="dim-left">${esc(r.account || "—")}</td>
      <td class="dim-left">${vizStatusPill(r.status)}</td>
      ${cell(ok ? r.followers : null)}
      ${cell(ok ? r.likes : null)}
      ${cell(ok ? r.following : null)}
      ${cell(ok ? r.periodViews : null)}
      <td>${ratio(r.likeRatio) ?? '<span class="dim-muted">—</span>'}</td>
      <td>${ratio(r.viewRatio) ?? '<span class="dim-muted">—</span>'}</td>
      ${cell(ok ? r.viralCount : null)}
    </tr>`;
  }).join("");

  const totals = PLAT_VIZ.reduce(
    (acc, p) => {
      const r = model.raw[p.key];
      if (!r.ok) return acc;
      acc.followers += r.followers;
      acc.likes += r.likes;
      acc.views += r.periodViews;
      acc.viral += r.viralCount;
      return acc;
    },
    { followers: 0, likes: 0, views: 0, viral: 0 }
  );

  $("dimTableWrap").innerHTML = `
    <table class="dim-table">
      <thead>
        <tr>
          <th>平台</th><th>账号</th><th>状态</th><th>粉丝(累计)</th><th>获赞(累计)</th>
          <th>关注</th><th>播放(近7日)</th><th>获赞粉丝比</th><th>播放粉丝比</th><th>爆款储备</th>
        </tr>
      </thead>
      <tbody>
        ${rows}
        <tr>
          <td class="dim-left dim-strong">合计</td>
          <td class="dim-left dim-muted">不含未登录平台</td>
          <td class="dim-left dim-muted">—</td>
          <td class="dim-strong">${fmtNum(totals.followers)}</td>
          <td class="dim-strong">${fmtNum(totals.likes)}</td>
          <td class="dim-muted">—</td>
          <td class="dim-strong">${fmtNum(totals.views)}</td>
          <td>${totals.followers ? (totals.likes / totals.followers).toFixed(2) : "—"}</td>
          <td>${totals.followers ? (totals.views / totals.followers).toFixed(2) : "—"}</td>
          <td class="dim-strong">${totals.viral}</td>
        </tr>
      </tbody>
    </table>`;

  $("dimTableMeta").textContent = `四平台 6 维 · ${model.historyCount} 条快照`;
  $("dimTableNote").innerHTML =
    "口径：粉丝/获赞/关注为累计值；播放为近 7 日周期值（与累计不混算）；获赞粉丝比＝获赞÷粉丝（每个粉丝贡献几个赞）；播放粉丝比＝近7日播放÷粉丝（内容的粉丝外触达倍数）；爆款储备＝本地已采集同行爆款条数。缺失值一律留空，不补 0。";
}

function renderCharts(d) {
  const wrap = $("platformCharts");
  if (!wrap) return;
  if (!window.echarts) {
    wrap.innerHTML = `<div class="empty-state"><strong>图表库未加载</strong>请确认 web/vendor/echarts.min.js 存在并重启服务。</div>`;
    return;
  }

  const model = buildVizModel(d);
  const sig = JSON.stringify({ raw: model.raw, score: model.score, lines: model.lines });
  if (sig === state.vizSig) {
    resizeVizCharts();
    return;
  }
  state.vizSig = sig;

  disposeVizCharts();
  wrap.innerHTML = PLAT_VIZ.map((p) => {
    const r = model.raw[p.key];
    const ln = model.lines[p.key];
    const hasRadar = p.key !== "kuaishou" && r.ok && RADAR_DIMS.some((dim) => model.maxima[dim.key] > 0);
    const hasLine = ln.values.length > 0;
    return `
      <div class="chart-block">
        <div class="chart-block-head">
          <span class="platform-name" style="color:${p.color}">${p.name}</span>
          <span class="chart-block-sub">${esc(r.account && r.account !== p.name ? r.account : "创作者后台")} · ${vizStatusPill(r.status)}</span>
        </div>
        <div class="chart-duo">
          ${
            hasRadar
              ? `<div class="chart-box" id="vizRadar-${p.key}"></div>`
              : `<div class="chart-box-empty"><strong>六维雷达待生成</strong><span>${p.key === "kuaishou" ? "快手创作者后台未登录" : "暂无账号数据"}</span></div>`
          }
          ${
            hasLine
              ? `<div class="chart-box" id="vizLine-${p.key}"></div>`
              : `<div class="chart-box-empty"><strong>折线待生成</strong><span>${p.key === "kuaishou" ? "快手创作者后台未登录" : "暂无可用序列"}</span></div>`
          }
        </div>
        <div class="chart-block-note">${vizLineNote(p, model)}${vizRadarHint(p, model)}</div>
      </div>`;
  }).join("");

  state.vizCharts = {};
  PLAT_VIZ.forEach((p) => {
    const radarEl = $(`vizRadar-${p.key}`);
    if (radarEl) {
      const c = echarts.init(radarEl, null, { renderer: "canvas" });
      c.setOption(radarOption(p, model));
      state.vizCharts[`radar-${p.key}`] = c;
    }
    const lineEl = $(`vizLine-${p.key}`);
    if (lineEl) {
      const c = echarts.init(lineEl, null, { renderer: "canvas" });
      c.setOption(lineOption(p, model));
      state.vizCharts[`line-${p.key}`] = c;
    }
  });

  renderDimTable(model);
}

window.addEventListener("resize", () => {
  clearTimeout(window.__vizResizeTimer);
  window.__vizResizeTimer = setTimeout(() => resizeVizCharts(), 160);
});

const PLAT_LOGIN = [
  { name: "抖音创作者中心", url: "https://creator.douyin.com" },
  { name: "小红书创作服务平台", url: "https://creator.xiaohongshu.com" },
  { name: "快手创作者服务平台", url: "https://cp.kuaishou.com" },
  { name: "B站创作中心", url: "https://member.bilibili.com" },
];

async function loadHealth(force = false) {
  if (state.health && !force) return state.health;
  try {
    state.health = await api("/api/health");
  } catch {
    state.health = null;
  }
  return state.health;
}

function renderFirstRun(d) {
  const card = $("firstRunCard");
  if (!card || !d) return;
  const platforms = d.accounts?.platforms || {};
  const okCount = Object.values(platforms).filter((p) => p.status === "ok").length;
  card.style.display = okCount === 0 ? "" : "none";
  if (okCount > 0) return;

  if (!$("frLinks").dataset.ready) {
    $("frLinks").innerHTML = PLAT_LOGIN.map(
      (l) => `<a class="fr-link" href="${l.url}" target="_blank" rel="noreferrer">${l.name}</a>`
    ).join("");
    $("frLinks").dataset.ready = "1";
  }

  const deps = state.health?.deps || {};
  const mark = (v) => (v ? "✓" : "✗");
  if (state.health) {
    $("firstRunDeps").textContent = `Python ${deps.python || "?"} · Ego ${mark(deps.ego_browser)} · 飞书CLI ${mark(deps.lark_cli)} · ffmpeg ${mark(deps.ffmpeg)}`;
    $("firstRunDeps").className = "pill " + (deps.ego_browser ? "pill-ok" : "pill-warn");
  } else {
    $("firstRunDeps").textContent = "环境自检不可用";
    $("firstRunDeps").className = "pill pill-warn";
  }
}

function renderOverview(d) {
  const platforms = d.accounts?.platforms || {};
  const list = Object.entries(platforms);
  const cumFollowers = (p) => Number((p.cumulative && p.cumulative.followers) ?? p.followers ?? 0);
  const periodViews = (p) => Number((p.period && p.period.views) ?? 0);
  const totalFollowers = list.reduce((s, [, p]) => s + cumFollowers(p), 0);
  const totalViews = list.reduce((s, [, p]) => s + periodViews(p), 0);
  const highIntent = (d.comments || []).filter((c) => c.intent === "high_intent").length;
  const replied = (d.comments || []).filter((c) => c.reply_status === "sent").length;
  const jyAll = d.jianying_queue || [];
  const jyQueued = jyAll.filter((j) => j.status === "queued" || j.status === "running").length;
  const jyDone = jyAll.filter((j) => j.status === "completed").length;

  $("mTotalFollowers").textContent = fmtNum(totalFollowers);
  $("mTotalViews").textContent = fmtNum(totalViews);
  $("mHighIntent").textContent = String(highIntent);
  $("mReplyProgress").textContent = `已通过 EGO 自动回复 ${replied} 条`;
  $("mJianyingCount").textContent = String(jyAll.length);
  $("mJianyingSub").textContent = `待派发/运行 ${jyQueued} · 已完成 ${jyDone}`;

  const hist = d.accounts_history || [];
  if (hist.length >= 2) {
    const prev = hist[hist.length - 2];
    const df = totalFollowers - Number(prev.total_followers || 0);
    const dv = totalViews - Number(prev.total_period_views ?? prev.total_views ?? 0);
    $("mFollowersDelta").textContent = `较上次快照 ${df >= 0 ? "+" : ""}${fmtNum(df)}`;
    $("mViewsDelta").textContent = `较上次快照 ${dv >= 0 ? "+" : ""}${fmtNum(dv)}`;
  } else {
    $("mFollowersDelta").textContent = hist.length ? "已记录首次真实快照" : "尚未采集真实快照";
    $("mViewsDelta").textContent = hist.length ? `采集时间 ${hist[0].captured_at}` : "点击下方采集真实数据";
  }

  $("accountsUpdatedAt").textContent = d.accounts?.updated_at
    ? `最近真实采集时间：${d.accounts.updated_at}`
    : "尚未采集 · 请确保 Ego Lite 已登录对应平台创作者后台";

  const statusPill = (st) => {
    if (st === "ok") return `<span class="pill pill-ok">已采集</span>`;
    if (st === "needs_login") return `<span class="pill pill-warn">需登录</span>`;
    if (st === "error") return `<span class="pill pill-err">异常</span>`;
    return `<span class="pill">未采集</span>`;
  };

  $("platformCards").innerHTML = list
    .map(([key, p]) => {
      const cum = p.cumulative || {};
      const pd = p.period || {};
      const showData = p.status === "ok";
      const followers = showData ? (cum.followers ?? p.followers ?? null) : null;
      const likes = showData ? (cum.likes ?? p.likes ?? null) : null;
      const views = showData ? (pd.views ?? cum.views ?? p.views ?? null) : null;
      const viewsTag = pd.views ? (pd.days ? `近${pd.days}日` : "周期") : (cum.views ? "累计" : "—");
      const windowText = pd.views && pd.start && pd.end ? `${pd.start}~${pd.end}` : "";
      const sus = (p.suspects || []).length;
      const stat = (label, value, tag) => `
        <div class="stat-mini">
          <span>${label}${tag ? ` <em style="font-style:normal;font-size:10.5px;opacity:.62">${tag}</em>` : ""}</span>
          <strong>${value === null || value === undefined ? "—" : fmtNum(value)}</strong>
        </div>`;
      return `
      <div class="item-card">
        <div class="platform-card-head">
          <div class="platform-name">${esc(p.name)} ${p.nickname && p.status === "ok" ? `<span style="font-size:12px;font-weight:500;color:var(--text-muted);display:inline-block;max-width:112px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;vertical-align:bottom">${esc(p.nickname)}</span>` : ""}</div>
          <div style="display:flex;gap:6px;align-items:center;">
            ${sus ? `<span class="pill pill-err" title="${esc((p.suspects || []).join("；"))}">口径告警 ${sus}</span>` : ""}
            ${statusPill(p.status)}
          </div>
        </div>
        <div class="platform-stats">
          ${stat("粉丝", followers, "累计")}
          ${stat("获赞", likes, cum.likes !== null && cum.likes !== undefined ? "累计" : "")}
          ${stat("播放", views, viewsTag)}
          ${stat("关注", cum.following ?? null, "")}
        </div>
        <div style="font-size:11.5px; color:var(--text-muted); line-height:1.4;">
          ${esc(p.note || "")}${windowText ? ` · 统计周期 ${esc(windowText)}` : ""}
        </div>
      </div>`;
    })
    .join("");

  const reviews = d.reviews || [];
  if (!reviews.length) {
    $("reviewContainer").innerHTML = `
      <div class="empty-state">
        <strong>暂无每日复盘记录</strong>
        先通过 Ego Lite 采集账号/爆款/评论真实数据，然后点击右上角「立即生成今日真实复盘」。
      </div>`;
  } else {
    $("reviewContainer").innerHTML = reviews
      .slice(0, 5)
      .map(
        (r) => `
        <div class="item-card" style="margin-bottom:12px;">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <strong>${esc(r.date)} 每日复盘</strong>
            <span class="pill pill-blue">${esc(r.created_at)} · ${r.engine === "llm" ? "大模型增强" : "本地真实统计"}</span>
          </div>
          <div class="code-box">${esc(r.summary_md)}</div>
        </div>`
      )
      .join("");
  }

  renderCharts(d);
}

function renderViral(d) {
  const items = d.viral_videos || [];
  $("viralCountLabel").textContent = `${items.length} 条`;
  if (!items.length) {
    $("viralList").innerHTML = `
      <div class="empty-state">
        <strong>爆款库为空</strong>
        在上方输入行业关键词并勾选平台，点击「启动 Ego Lite 采集同行爆款」即可实时抓取真实视频。
      </div>`;
    return;
  }

  $("viralList").innerHTML = `
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>平台 / 关键词</th>
            <th>爆款标题与作者</th>
            <th>点赞 / 爆款分</th>
            <th>快捷转化流转</th>
          </tr>
        </thead>
        <tbody>
          ${items
            .map(
              (v) => `
            <tr>
              <td>
                <span class="pill pill-blue">${esc(v.platform_name)}</span>
                <div style="font-size:11.5px;color:var(--text-muted);margin-top:4px;">${esc(v.keyword)}</div>
              </td>
              <td>
                <div style="font-weight:650;line-height:1.4;">${esc(v.title)}</div>
                <div style="font-size:12px;color:var(--text-muted);margin-top:4px;">
                  @${esc(v.author)} ${v.publish_time ? `· ${esc(v.publish_time)}` : ""}
                </div>
              </td>
              <td style="white-space:nowrap;">
                <strong>${fmtNum(v.likes)}</strong>
                <div style="font-size:11.5px;color:var(--green);">指数 ${esc(v.viral_score)}</div>
              </td>
              <td>
                <div class="form-row">
                  <button class="btn btn-sm" onclick="sendToFeishu('${esc(v.id)}')">妙记拆解</button>
                  <button class="btn btn-sm" onclick="sendToComments('${esc(v.id)}')">采评论截流</button>
                  <a class="btn btn-ghost btn-sm" href="${esc(v.url)}" target="_blank" rel="noopener">原视频</a>
                </div>
              </td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>`;
}

function renderCompetitors(d) {
  const items = d.competitors || [];
  $("compCountLabel").textContent = `${items.length} 位`;
  if (!items.length) {
    $("competitorList").innerHTML = `
      <div class="empty-state">
        <strong>暂无对标博主</strong>
        在上方输入同行博主主页链接或昵称，通过 Ego Lite 抓取其真实主页数据与近期作品。
      </div>`;
    return;
  }

  $("competitorList").innerHTML = `<div class="grid-2">${items
    .map(
      (c) => `
      <div class="item-card">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
          <div>
            <div class="item-title">${esc(c.nickname)} <span class="pill pill-blue">${esc(c.platform_name)}</span></div>
            <div style="font-size:12px;color:var(--text-muted);margin-top:4px;">${esc(c.bio || "无简介")}</div>
          </div>
          <a class="btn btn-ghost btn-sm" href="${esc(c.profile_url)}" target="_blank" rel="noopener">主页</a>
        </div>
        <div class="item-meta">
          <span>粉丝 <strong>${fmtNum(c.followers)}</strong></span>
          <span>获赞 <strong>${fmtNum(c.total_likes)}</strong></span>
          <span>更新于 ${esc(c.updated_at)}</span>
        </div>
        <div style="display:flex;flex-direction:column;gap:6px;">
          ${(c.recent_works || [])
            .slice(0, 5)
            .map(
              (w) => `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:12.5px;padding:7px 10px;border-radius:10px;background:rgba(255,255,255,0.65);">
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(w.title)}</span>
              <div style="display:flex;gap:6px;flex-shrink:0;">
                <span class="pill">${fmtNum(w.likes)}赞</span>
                <button class="btn btn-ghost btn-sm" style="padding:3px 9px;" onclick="quickCommentUrl('${esc(c.platform)}','${esc(w.url)}')">采评论</button>
              </div>
            </div>`
            )
            .join("")}
        </div>
      </div>`
    )
    .join("")}</div>`;
}

function renderStudio(d) {
  const scripts = d.scripts || [];
  $("scriptsCountLabel").textContent = `${scripts.length} 份`;
  if (!scripts.length) {
    $("scriptsList").innerHTML = `
      <div class="empty-state">
        <strong>暂无拆解脚本</strong>
        在左侧填写飞书妙记链接、本机音视频路径或粘贴逐字稿，即可生成爆款拆解与仿写脚本。
      </div>`;
  } else {
    $("scriptsList").innerHTML = scripts
      .map(
        (s) => `
        <div class="item-card" style="margin-bottom:12px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <div class="item-title">${esc(s.title)}</div>
            <span class="pill">${esc(s.created_at)}</span>
          </div>
          <div style="font-size:12.5px;"><strong>前3秒钩子：</strong>${esc(s.hook_3s)}</div>
          <div class="code-box">${esc(s.rewritten_script)}</div>
          <div class="form-row">
            <button class="btn btn-success btn-sm" onclick="fillJianyingFromScript('${esc(s.id)}')">🎬 填入剪映 MCP 剪辑单</button>
            <button class="btn btn-ghost btn-sm" onclick="copyText(${JSON.stringify(s.rewritten_script)})">复制口播稿</button>
          </div>
        </div>`
      )
      .join("");
  }

  const queue = d.jianying_queue || [];
  $("jyQueueCountLabel").textContent = `${queue.length} 个任务`;
  if (!queue.length) {
    $("jianyingQueueList").innerHTML = `
      <div class="empty-state">
        <strong>剪映 MCP 队列为空</strong>
        在右上角填写剪辑需求或从左侧脚本一键填入，生成标准剪映 MCP 任务单后即可由 WorkBuddy / 豆包工作 调用本地剪映执行。
      </div>`;
  } else {
    const statusMap = {
      queued: ["待宿主 Agent 派发", "pill-warn"],
      running: ["剪映剪辑中", "pill-blue"],
      completed: ["已完成", "pill-ok"],
      failed: ["失败", "pill-err"],
    };
    $("jianyingQueueList").innerHTML = queue
      .map((j) => {
        const [lb, cls] = statusMap[j.status] || [j.status, "pill"];
        return `
        <div class="item-card" style="margin-bottom:12px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <div class="item-title">${esc(j.title)}</div>
            <span class="pill ${cls}">${esc(lb)}</span>
          </div>
          <div class="item-meta">
            <span>ID: ${esc(j.id)}</span>
            <span>模式: ${esc(j.kind)}</span>
            ${j.jianying_task_id ? `<span>剪映Task: ${esc(j.jianying_task_id)}</span>` : ""}
          </div>
          <div class="code-box" style="max-height:110px;overflow:auto;">${esc(j.user_request)}</div>
          <div class="form-row">
            <button class="btn btn-primary btn-sm" onclick="copyJianyingPrompt('${esc(j.id)}')">📋 复制给 WorkBuddy / 豆包执行剪映 MCP</button>
            ${j.status !== "completed" ? `<button class="btn btn-ghost btn-sm" onclick="markJianyingDone('${esc(j.id)}')">标记已完成</button>` : ""}
          </div>
        </div>`;
      })
      .join("");
  }
}

function renderComments(d) {
  let items = d.comments || [];
  if (state.commentFilter === "high_intent") {
    items = items.filter((c) => c.intent === "high_intent");
  } else if (state.commentFilter === "inquiry") {
    items = items.filter((c) => c.intent === "inquiry");
  } else if (state.commentFilter === "pending") {
    items = items.filter((c) => c.reply_status === "pending");
  }

  if (!items.length) {
    $("commentsList").innerHTML = `
      <div class="empty-state">
        <strong>当前筛选下暂无评论</strong>
        在上方选择「指定视频评论（截流）」或「只采集自己账号评论」，点击启动 Ego Lite 真实采集。
      </div>`;
    return;
  }

  const intentClass = (it) =>
    it === "high_intent" ? "pill-err" : it === "inquiry" ? "pill-warn" : "pill";
  const replyBadge = (st) => {
    if (st === "sent") return `<span class="pill pill-ok">已自动回复</span>`;
    if (st === "failed" || st === "blocked") return `<span class="pill pill-err">${st === "blocked" ? "敏感词拦截" : "回复失败"}</span>`;
    if (st === "skipped") return `<span class="pill">已忽略</span>`;
    return `<span class="pill pill-blue">待回复</span>`;
  };

  $("commentsList").innerHTML = items
    .map(
      (c) => `
      <div class="item-card" style="margin-bottom:10px;">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
          <label style="display:flex; align-items:center; gap:8px; cursor:pointer;">
            <input type="checkbox" ${state.selectedCommentIds.has(c.id) ? "checked" : ""} onchange="toggleCommentSelect('${esc(c.id)}', this.checked)" />
            <strong>@${esc(c.author)}</strong>
            <span class="pill">${esc(c.platform_name)} · ${c.source_mode === "mine" ? "自己账号" : "视频截流"}</span>
            <span class="pill ${intentClass(c.intent)}">${esc(c.intent_label)} (${esc(c.intent_score)}分)</span>
          </label>
          ${replyBadge(c.reply_status)}
        </div>
        <div style="font-size:13.5px; line-height:1.5;">${esc(c.content)}</div>
        <div class="form-row">
          <input class="input" style="flex:1;" value="${esc(c.reply_draft || "")}" placeholder="编辑将由 Ego Lite 自动发送的回复话术..." onchange="saveCommentDraft('${esc(c.id)}', this.value)" />
          <a class="btn btn-ghost btn-sm" href="${esc(c.source_url)}" target="_blank" rel="noopener">原页面</a>
        </div>
        ${c.reply_error ? `<div style="font-size:12px;color:var(--red);">提示：${esc(c.reply_error)}</div>` : ""}
      </div>`
    )
    .join("");
}

function renderSettings(d) {
  const s = d.settings || {};
  const sc = s.pipeline_schedule || {};
  $("setSchedEnabled").checked = !!sc.enabled;
  $("setCollectTime").value = sc.daily_collect_time || "09:00";
  $("setReviewTime").value = sc.daily_review_time || "21:00";
  $("setKeywords").value = (sc.keywords || []).join(", ");
  $("setMinDelay").value = s.reply_min_delay_sec ?? 15;
  $("setMaxDelay").value = s.reply_max_delay_sec ?? 45;
  $("setHourlyLimit").value = s.reply_hourly_limit ?? 20;
  $("setHookTemplate").value = s.reply_hook_template || "";
  $("setBannedWords").value = (s.reply_banned_words || []).join(", ");
  $("setFeishuUrl").value = s.feishu_minutes_url || "";
  $("setPersona").value = s.brand_persona || "";
  $("setLlmUrl").value = s.llm_base_url || "";
  $("setLlmModel").value = s.llm_model || "";
  $("setLlmKey").placeholder = s.llm_api_key_masked ? `已配置 (${s.llm_api_key_masked})` : "留空则使用本地规则引擎";
}

// Global action helpers referenced from inline onclick
async function loadFeishuMinutes(force) {
  if (state.minutes && !force) return state.minutes;
  const sel = $("fsMinuteSelect");
  sel.innerHTML = '<option value="">加载中…</option>';
  try {
    const res = await api("/api/feishu/minutes");
    state.minutes = res.items || [];
    if (!state.minutes.length) {
      sel.innerHTML = '<option value="">（我的妙记里还没有内容，可先上传本地音视频）</option>';
      return [];
    }
    sel.innerHTML = state.minutes
      .map((m) => `<option value="${esc(m.token)}">${esc((m.title || "未命名妙记").slice(0, 30))}　${esc((m.description || "").slice(0, 40))}</option>`)
      .join("");
    return state.minutes;
  } catch (e) {
    sel.innerHTML = `<option value="">读取妙记失败：${esc(e.message)}</option>`;
    return [];
  }
}

window.sendToFeishu = async (vidId) => {
  const v = (state.data?.viral_videos || []).find((x) => x.id === vidId);
  if (!v) return;
  $("fsTitle").value = v.title || "";
  $("fsSourceUrl").value = v.url || "";
  $("fsUrl").value = "";
  $("fsMediaPath").value = "";
  $("fsTranscript").value = "";
  switchView("studio");
  const list = await loadFeishuMinutes();
  const title = (v.title || "").trim();
  const hit = list.find((m) => title && (m.title.includes(title.slice(0, 12)) || title.includes(m.title.slice(0, 12))));
  if (hit) {
    $("fsMinuteSelect").value = hit.token;
    toast(`已带入「${v.title.slice(0, 16)}」，并匹配到妙记「${hit.title}」，点按钮即可拆解`);
  } else if (list.length) {
    toast("已带入爆款标题与来源链接：请在上方选一条对应妙记，或填本地视频路径后拆解");
  }
};

window.sendToComments = (vidId) => {
  const v = (state.data?.viral_videos || []).find((x) => x.id === vidId);
  if (!v) return;
  window.quickCommentUrl(v.platform, v.url);
};

window.quickCommentUrl = (platform, url) => {
  state.commentMode = "video";
  document.querySelectorAll("#commentModeSeg .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === "video");
  });
  $("cmtVideoUrlWrap").style.display = "flex";
  $("cmtPlatform").value = platform || "douyin";
  $("cmtVideoUrl").value = url || "";
  switchView("comments");
  toast("已带入目标视频链接，可直接点击采集评论");
};

window.fillJianyingFromScript = (scriptId) => {
  const s = (state.data?.scripts || []).find((x) => x.id === scriptId);
  if (!s) return;
  $("jyTitle").value = `宣传成片 - ${(s.title || "").slice(0, 22)}`;
  $("jyRequest").value =
    `请帮我按以下爆款口播脚本在剪映中制作一条竖屏 9:16 短视频，去除多余气口，添加高转化动效字幕与节奏卡点：\n\n${s.rewritten_script}`;
  $("jyRequest").dataset.scriptId = s.id;
  toast("已填入剪映 MCP 剪辑单，补充素材路径后点击加入队列");
};

window.copyText = async (text) => {
  try {
    await navigator.clipboard.writeText(text);
    toast("已复制到剪贴板");
  } catch {
    toast("复制失败，请手动选中复制");
  }
};

window.copyJianyingPrompt = async (id) => {
  const item = (state.data?.jianying_queue || []).find((x) => x.id === id);
  if (!item) return;
  await window.copyText(item.agent_dispatch_prompt || "");
  toast("已复制剪映 MCP 派发指令，直接发送给 WorkBuddy / 豆包工作即可执行");
};

window.markJianyingDone = async (id) => {
  await api("/api/jianying/update", {
    method: "POST",
    body: JSON.stringify({ id, status: "completed" }),
  });
  toast("已标记该剪映任务完成");
  loadState();
};

window.toggleCommentSelect = (id, checked) => {
  if (checked) state.selectedCommentIds.add(id);
  else state.selectedCommentIds.delete(id);
};

window.saveCommentDraft = async (id, value) => {
  try {
    await api("/api/comments/update", {
      method: "POST",
      body: JSON.stringify({ id, reply_draft: value }),
    });
    toast("回复草稿已保存");
  } catch (err) {
    toast(err.message);
  }
};

function bindEvents() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  $("btnToggleLog").addEventListener("click", () => {
    $("appShell").classList.toggle("log-collapsed");
  });

  $("btnRefreshState").addEventListener("click", () => {
    loadState();
    toast("已刷新本地真实数据");
  });

  $("btnCollectAccounts").addEventListener("click", async () => {
    try {
      setBtnBusy("btnCollectAccounts", true);
      toast("正在通过 Ego Lite 采集四平台账号，约 1 分钟，右侧日志实时输出");
      const res = await api("/api/collect/accounts", { method: "POST", body: JSON.stringify({}) });
      if (!res.accepted) {
        setBtnBusy("btnCollectAccounts", false);
        toast(res.message || "任务未启动");
      }
    } catch (e) {
      toast(e.message);
    }
  });

  $("btnGenerateReview").addEventListener("click", async () => {
    try {
      await api("/api/review/generate", { method: "POST", body: JSON.stringify({}) });
      toast("已基于真实数据生成今日复盘");
      loadState();
    } catch (e) {
      toast(e.message);
    }
  });

  $("btnCollectViral").addEventListener("click", async () => {
    const keyword = $("viralKeyword").value.trim();
    const platforms = Array.from(document.querySelectorAll("#viralPlatformChecks input:checked")).map((i) => i.value);
    const min_likes = Number($("viralMinLikes").value || 0);
    const limit = Number($("viralLimit").value || 12);
    if (!keyword) return toast("请先输入爆款关键词");
    try {
      const res = await api("/api/collect/viral", {
        method: "POST",
        body: JSON.stringify({ keyword, platforms, min_likes, limit }),
      });
      toast(res.accepted ? `已启动 Ego Lite 采集「${keyword}」` : res.message);
    } catch (e) {
      toast(e.message);
    }
  });

  $("btnCollectCompetitor").addEventListener("click", async () => {
    const platform = $("compPlatform").value;
    const target = $("compTarget").value.trim();
    if (!target) return toast("请输入对标博主主页链接或昵称");
    try {
      const res = await api("/api/collect/competitor", {
        method: "POST",
        body: JSON.stringify({ platform, target }),
      });
      toast(res.accepted ? "已启动 Ego Lite 采集对标博主" : res.message);
    } catch (e) {
      toast(e.message);
    }
  });

  $("btnRefreshMinutes").addEventListener("click", () => loadFeishuMinutes(true));

  $("btnFeishuDeconstruct").addEventListener("click", async () => {
    const payload = {
      title: $("fsTitle").value.trim(),
      feishu_url: $("fsUrl").value.trim(),
      minute_token: $("fsMinuteSelect").value || "",
      media_path: $("fsMediaPath").value.trim(),
      raw_transcript: $("fsTranscript").value.trim(),
      source_url: $("fsSourceUrl").value || "",
    };
    if (!payload.minute_token && !payload.feishu_url && !payload.media_path && !payload.raw_transcript) {
      return toast("请选择一条妙记、填妙记链接、指定本地文件或粘贴逐字稿");
    }
    setBtnBusy("btnFeishuDeconstruct", true, "拆解中…（读取妙记逐字稿）");
    try {
      const res = await api("/api/feishu/deconstruct", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      toast(res.accepted ? "已启动飞书妙记提取与拆解" : res.message);
    } catch (e) {
      toast(e.message);
    }
  });

  $("btnEnqueueJianying").addEventListener("click", async () => {
    const title = $("jyTitle").value.trim() || "自动剪辑任务";
    const kind = $("jyKind").value;
    const user_request = $("jyRequest").value.trim();
    const attachments = $("jyAttachments").value.trim();
    const script_id = $("jyRequest").dataset.scriptId || "";
    if (!user_request) return toast("请填写剪映剪辑要求或从左侧脚本填入");
    try {
      await api("/api/jianying/enqueue", {
        method: "POST",
        body: JSON.stringify({ title, kind, user_request, attachments, script_id }),
      });
      toast("已加入剪映 MCP 真实剪辑队列");
      loadState();
    } catch (e) {
      toast(e.message);
    }
  });

  document.querySelectorAll("#commentModeSeg .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.commentMode = btn.dataset.mode;
      document.querySelectorAll("#commentModeSeg .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      $("cmtVideoUrlWrap").style.display = state.commentMode === "video" ? "flex" : "none";
    });
  });

  document.querySelectorAll("#commentIntentFilter .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.commentFilter = btn.dataset.filter;
      document.querySelectorAll("#commentIntentFilter .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      renderComments(state.data || {});
    });
  });

  $("btnCollectComments").addEventListener("click", async () => {
    const platform = $("cmtPlatform").value;
    const video_url = $("cmtVideoUrl").value.trim();
    const max_count = Number($("cmtMaxCount").value || 25);
    if (state.commentMode === "video" && !video_url.startsWith("http")) {
      return toast("指定视频模式请输入完整视频链接");
    }
    try {
      const res = await api("/api/collect/comments", {
        method: "POST",
        body: JSON.stringify({ mode: state.commentMode, platform, video_url, max_count }),
      });
      toast(res.accepted ? "已启动 Ego Lite 真实评论采集" : res.message);
    } catch (e) {
      toast(e.message);
    }
  });

  $("btnSelectHighIntent").addEventListener("click", () => {
    const items = (state.data?.comments || []).filter(
      (c) => c.intent === "high_intent" && c.reply_status === "pending" && c.reply_draft
    );
    items.forEach((c) => state.selectedCommentIds.add(c.id));
    renderComments(state.data || {});
    toast(`已勾选 ${items.length} 条高意向待回复评论`);
  });

  $("btnSendReplies").addEventListener("click", async () => {
    const comment_ids = Array.from(state.selectedCommentIds);
    if (!comment_ids.length) return toast("请先勾选需要 EGO 自动回复的评论");
    try {
      const res = await api("/api/reply/send", {
        method: "POST",
        body: JSON.stringify({ comment_ids }),
      });
      toast(res.accepted ? `已启动 EGO 自动回复（${comment_ids.length} 条）` : res.message);
    } catch (e) {
      toast(e.message);
    }
  });

  const runPipe = async () => {
    const steps = Array.from(document.querySelectorAll("#pipelineNodes input:checked")).map((i) => i.value);
    try {
      const res = await api("/api/pipeline/run", {
        method: "POST",
        body: JSON.stringify({ steps }),
      });
      toast(res.accepted ? "已启动全自动内容流水线" : res.message);
    } catch (e) {
      toast(e.message);
    }
  };

  $("btnRunPipelineNow").addEventListener("click", runPipe);
  $("btnQuickPipeline").addEventListener("click", runPipe);

  $("btnSaveSettings").addEventListener("click", async () => {
    const keywords = $("setKeywords")
      .value.split(/[,，\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    const banned = $("setBannedWords")
      .value.split(/[,，\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    const payload = {
      feishu_minutes_url: $("setFeishuUrl").value.trim(),
      brand_persona: $("setPersona").value.trim(),
      llm_base_url: $("setLlmUrl").value.trim(),
      llm_model: $("setLlmModel").value.trim(),
      llm_api_key: $("setLlmKey").value.trim(),
      reply_min_delay_sec: Number($("setMinDelay").value || 15),
      reply_max_delay_sec: Number($("setMaxDelay").value || 45),
      reply_hourly_limit: Number($("setHourlyLimit").value || 20),
      reply_hook_template: $("setHookTemplate").value.trim(),
      reply_banned_words: banned,
      pipeline_schedule: {
        ...(state.data?.settings?.pipeline_schedule || {}),
        enabled: $("setSchedEnabled").checked,
        daily_collect_time: $("setCollectTime").value.trim() || "09:00",
        daily_review_time: $("setReviewTime").value.trim() || "21:00",
        keywords,
      },
    };
    try {
      await api("/api/settings/save", { method: "POST", body: JSON.stringify(payload) });
      $("setLlmKey").value = "";
      toast("配置与定时规则已保存");
      loadState();
    } catch (e) {
      toast(e.message);
    }
  });
}

bindEvents();
connectSSE();
loadState();
loadFeishuMinutes();
