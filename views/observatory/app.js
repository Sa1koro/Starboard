const byId = (id) => document.getElementById(id);
const picker = byId("group");
const refreshButton = byId("refresh");
const notice = byId("notice");
const numbers = new Intl.NumberFormat("zh-CN");
const number = (n) => numbers.format(n ?? 0);
const dateFormat = new Intl.DateTimeFormat("zh-CN", {
  month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});
const time = (at) => Number.isFinite(at) ? dateFormat.format(at * 1000) : "—";
let groups = [];

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text != null) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function uptime(seconds) {
  if (seconds < 60) return `${seconds} 秒`;
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor(seconds / 3600) % 24;
  return `${days ? `${days} 天 ` : ""}${hours ? `${hours} 小时 ` : ""}${Math.floor(seconds / 60) % 60} 分`;
}

function fields(id, entries) {
  byId(id).replaceChildren(...entries.map(([title, value, warning]) => {
    const pair = element("div");
    pair.append(element("dt", title), element("dd", value, warning ? "warning" : ""));
    return pair;
  }));
}

function showSettings({ version, uptime_s, now, settings = {} }) {
  byId("snapshot").textContent = `${version ?? ""} · 已运行 ${uptime(uptime_s ?? 0)} · ${time(now)} 更新`;
  const modes = { local: "本地规则", llm: "LLM 规划", decision: "决策模式" };
  const state = (on) => on ? "开启" : "关闭";
  const available = settings.search_sources?.join("、") || "没有可用的搜索工具";
  fields("settings", [
    ["当前模式", modes[settings.planner_mode] ?? "—"],
    ["规划器", settings.planner_ready ? "就绪" : "未就绪", settings.planner_mode !== "local" && !settings.planner_ready],
    ["察言观色", state(settings.smart_participation)],
    ["仅用图注", state(settings.caption_only)],
    ["联网检索", `${state(settings.search_enabled)} · ${available}`, settings.search_enabled && !settings.search_available],
  ]);
}

function sum(selection, section) {
  const totals = Object.create(null);
  for (const group of selection) {
    for (const [key, value] of Object.entries(group[section] ?? {})) {
      if (Number.isFinite(value)) totals[key] = (totals[key] ?? 0) + value;
    }
  }
  return totals;
}

function metrics(id, totals, labels) {
  fields(id, Object.entries(labels).map(([key, label]) => [
    label, number(totals[key]), (key === "failed" || key === "digest_failed") && totals[key] > 0,
  ]));
}

function showReasons(id, entries, empty) {
  const ranked = entries.filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  const list = element("ul", null, "ranked");
  for (const [cause, count] of ranked) {
    const row = element("li");
    row.append(element("span", cause), element("b", number(count)));
    list.append(row);
  }
  byId(id).replaceChildren(ranked.length ? list : element("p", empty, "muted"));
}

function showLog(events) {
  const recent = events.slice(0, 30);
  byId("log-info").textContent = recent.length ? `最新 ${recent.length} 条 · 本地时间` : "";
  const list = element("ol");
  for (const event of recent) {
    const row = element("li");
    const meta = element("div");
    const stamp = element("time", time(event.at));
    if (Number.isFinite(event.at)) stamp.dateTime = new Date(event.at * 1000).toISOString();
    meta.append(element("span", event.label), stamp);
    const detail = element("p");
    detail.append(element("b", event.stage), element("span", event.reason));
    row.append(meta, detail);
    list.append(row);
  }
  byId("log").replaceChildren(recent.length ? list : element("p", "暂无决策记录", "empty"));
}

function showTrend(selection) {
  const buckets = new Map();
  for (const group of selection) {
    for (const { at, observed, posted } of group.hours ?? []) {
      if (!Number.isFinite(at)) continue;
      const hour = buckets.get(at) ?? { at, observed: 0, posted: 0 };
      hour.observed += observed ?? 0;
      hour.posted += posted ?? 0;
      buckets.set(at, hour);
    }
  }
  // Use only reported hours. Each series has its own scale so deliveries remain legible.
  const hours = [...buckets.values()].sort((a, b) => a.at - b.at).slice(-24);
  const trend = byId("trend");
  const reading = byId("reading");
  if (!hours.length) {
    reading.textContent = "";
    trend.replaceChildren(element("p", "暂无小时数据", "empty"));
    return;
  }
  const axis = element("div", null, "axis");
  const chart = element("div", null, "chart");
  const series = { observed: "观测", posted: "送达" };
  const peaks = {};
  for (const [key, label] of Object.entries(series)) {
    peaks[key] = Math.max(...hours.map((h) => h[key]));
    const caption = element("div");
    caption.append(element("b", label), element("span", `峰值 ${number(peaks[key])}`));
    axis.append(caption);
  }
  axis.append(element("span", "时"));
  let selected;
  const stride = Math.ceil(hours.length / 5);
  hours.forEach((hour, index) => {
    const column = element("button");
    column.type = "button";
    column.title = `${time(hour.at).slice(0, -3)} · 观测 ${number(hour.observed)} · 送达 ${number(hour.posted)}`;
    column.setAttribute("aria-label", column.title);
    column.setAttribute("aria-pressed", "false");
    for (const key of Object.keys(series)) {
      const track = element("span", null, "track");
      const bar = element("span");
      if (hour[key]) bar.style.height = `max(3px, ${100 * hour[key] / peaks[key]}%)`;
      track.append(bar);
      column.append(track);
    }
    const last = index === hours.length - 1;
    const tick = last || (index % stride === 0 && hours.length - index > stride / 2);
    column.append(element("span", tick ? String(new Date(hour.at * 1000).getHours()).padStart(2, "0") : ""));
    function select() {
      selected?.setAttribute("aria-pressed", "false");
      column.setAttribute("aria-pressed", "true");
      selected = column;
      reading.textContent = column.title;
    }
    column.addEventListener("mouseenter", select);
    column.addEventListener("focus", select);
    column.addEventListener("click", select);
    chart.append(column);
    if (last) select();
  });
  trend.replaceChildren(axis, chart);
}

function renderSelection() {
  const selection = groups.filter((g) => !picker.value || g.label === picker.value);
  const counts = sum(selection, "counts");
  for (const key of ["observed", "views", "planner", "requests", "posted"]) {
    byId(key).textContent = number(counts[key]);
  }
  metrics("other", counts, { direct: "直接对话", followups: "免 @ 续聊", greetings: "本地问候" });
  metrics("modes", sum(selection, "modes"), { casual: "日常", lore: "卡丘设定", assistant: "助手" });
  metrics("outcomes", counts, { muted: "静默", cancelled: "取消", skipped: "跳过", repeat: "重复" });
  metrics("digest", counts, { digest_ok: "成功", digest_failed: "失败" });
  const tokens = sum(selection, "tokens");
  const cached = tokens.input_cached ?? 0;
  const input = cached + (tokens.input_other ?? 0);
  fields("tokens", [
    ["其他输入", number(tokens.input_other)],
    ["缓存输入", number(cached)],
    ["缓存命中率", input ? `${Math.round(100 * cached / input)}%` : "—"],
    ["输出", number(tokens.output)],
  ]);

  const search = sum(selection, "search");
  const images = sum(selection, "images");
  const searchLabels = { attempts: "尝试", hits: "命中", miss: "未命中" };
  metrics("search", search, searchLabels);
  metrics("images", images, { seen: "收到", caption: "图注", follow: "追问", targeted: "定向", failed: "失败" });
  const causes = Object.entries(search).filter(([key]) => !Object.hasOwn(searchLabels, key));
  showReasons("search-reasons", causes, search.miss ? "未提供未命中原因" : "暂无未命中记录");

  const events = selection.flatMap((g) => (g.events ?? []).map((e) => ({ ...e, label: g.label })))
    .sort((a, b) => b.at - a.at);
  const reasons = Object.entries(sum(selection, "reasons"));
  showReasons("reasons", reasons, "暂无决策原因");
  // The image counter has no cause breakdown. Surface explicit image labels, never infer counts from the log.
  const imageTag = /图片|识图|图注|看图|视觉|图像|多模态|追图|读图/;
  const imageEvent = events.find((e) => e.reason && imageTag.test(`${e.stage} ${e.reason}`));
  const fallback = images.failed ? "未提供图片失败原因" : "暂无图片失败记录";
  showReasons("image-reasons", reasons.filter(([name]) => imageTag.test(name)),
    imageEvent ? `最近 · ${imageEvent.stage}：${imageEvent.reason}` : fallback);
  showTrend(selection);
  showLog(events);
}

function showSnapshot(data) {
  const previous = picker.value;
  groups = data.groups;
  const all = element("option", `全部群聊（${groups.length}）`);
  all.value = "";
  picker.replaceChildren(all, ...groups.map((group) => element("option", group.label)));
  picker.value = groups.some((g) => g.label === previous) ? previous : "";
  showSettings(data);
  byId("overview").hidden = false;
  byId("empty").hidden = groups.length > 0;
  byId("participation").hidden = byId("dashboard").hidden = !groups.length;
  if (groups.length) renderSelection();
}

async function refresh() {
  picker.disabled = refreshButton.disabled = true;
  notice.hidden = false;
  notice.className = "";
  notice.textContent = "正在读取观测数据…";
  const bridge = window.AstrBotPluginView;
  let message = "未连接 AstrBot。请从 WebUI 的「扩展功能」打开星绘观测台。";
  try {
    await bridge.ready();
    message = "读取失败。请检查 Starboard 插件是否启用，然后点击「刷新」重试。";
    const data = await bridge.apiGet("observatory");
    message = "观测数据格式不符，请确认插件与页面版本一致。";
    if (!Array.isArray(data?.groups) || data.groups.some((g) => typeof g?.label !== "string")) {
      throw new Error(message);
    }
    showSnapshot(data);
    notice.hidden = true;
  } catch {
    notice.className = "warning";
    notice.textContent = message + (byId("overview").hidden ? "" : " 当前显示上次成功读取的数据。");
  } finally {
    picker.disabled = !groups.length;
    refreshButton.disabled = false;
  }
}

picker.addEventListener("change", renderSelection);
refreshButton.addEventListener("click", refresh);
refresh();
