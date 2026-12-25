const $ = (name) => document.getElementById(`review-${name}`);
const size = 15;
const kinds = { chime: "主动开口", direct: "点名", followup: "续聊", silent: "没开口" };
const modes = { casual: "闲聊", lore: "卡丘", assistant: "认真" };
const formatError = "审阅数据格式不符，请确认插件与页面版本一致。";

async function request(action, params = {}) {
  let data;
  try {
    data = await window.AstrBotPluginView.apiPost("review", { action, ...params });
  } catch {
    throw new Error("未能连接审阅服务，请检查插件和登录状态。");
  }
  if (data?.ok !== true) throw new Error(data?.error || formatError);
  return data;
}

function reviewed(row) {
  return Boolean(row.approved || row.decision_score || row.reply_score || row.preferred || row.note);
}

export function createReview({ element, time, number }) {
  const narrow = window.matchMedia("(max-width: 840px)");
  const picker = $("group");
  const workspace = $("workspace");
  const list = $("list");
  const reader = $("reader");
  const editor = $("editor");
  const dialog = $("dialog");
  let groups = [];
  let group;
  let previousGroup;
  let retention;
  let profiles = false;
  let filters = {};
  let page = 1;
  let total = 0;
  let items = [];
  let index = -1;
  let current;
  let baseline;
  let dirty = false;
  let busy = false;
  // The bridge has no abort signal. Changing group, page or record invalidates older reads.
  let generation = 0;

  function status(message = "", warning = false) {
    $("status").textContent = message;
    $("status").classList.toggle("warning", warning);
  }

  function feedback(message, warning = false) {
    $("feedback").textContent = message;
    $("feedback").classList.toggle("warning", warning);
  }

  // The plugin iframe supports in-page dialogs but blocks native prompts.
  function ask(question, consequence, action) {
    $("question").textContent = question;
    $("consequence").textContent = consequence;
    $("cancel").textContent = action ? "继续编辑" : "关闭";
    $("confirm").hidden = !action;
    $("confirm").textContent = action || "";
    $("download").hidden = Boolean(action);
    dialog.returnValue = "";
    return new Promise((resolve) => {
      dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
      dialog.showModal();
    });
  }

  async function canChange() {
    if (busy) return false;
    return !dirty || ask("放弃未保存的反馈？", "离开这条记录后，本次修改将丢失。", "放弃修改");
  }

  function clearDetail() {
    generation++;
    current = null;
    index = -1;
    dirty = false;
    baseline = null;
    reader.hidden = $("detail").hidden = true;
    workspace.classList.remove("reading");
    list.querySelector('[aria-current="true"]')?.removeAttribute("aria-current");
    for (const name of ["exchange", "thread", "facts"]) $(name).replaceChildren();
    editor.reset();
    $("export").disabled = false;
  }

  async function leave() {
    if (!await canChange()) return false;
    clearDetail();
    status();
    picker.hidden = workspace.hidden = $("setup").hidden = true;
    picker.replaceChildren();
    list.replaceChildren();
    $("filters").reset();
    $("meta").textContent = "";
    items = [];
    groups = [];
    filters = {};
    if (group) previousGroup = group.id;
    group = null;
    $("summary").open = false;
    refreshStats();
    return true;
  }

  let statsVersion = 0;
  async function refreshStats() {
    const target = $("ratings");
    const tick = ++statsVersion;
    target.replaceChildren();
    if (!group || !$("summary").open) return;
    target.textContent = "正在计算评分…";
    try {
      const data = await request("summary", {group: group.id});
      if (tick !== statsVersion) return;
      target.replaceChildren();
      if (!data.items.length) target.textContent = "还没有保存反馈。";
      for (const row of data.items) {
        const format = (value, n) => n ? `${value} 分 (${n} 条)` : "未评";
        const block = element("div", null, "review-aggregate");
        block.append(element("strong", `${kinds[row.kind]} · ${row.model || "未记录模型"}`),
          element("span", row.variant || "—", "muted"),
          element("span", `决策 ${format(row.decision, row.dn)}`),
          element("span", `回复 ${format(row.response, row.rn)}`),
          element("span", `已审 ${row.n} · 已批准 ${row.approved}`, "muted"));
        target.append(block);
      }
    } catch (error) {
      if (tick === statsVersion) target.textContent = error.message;
    }
  }
  $("summary").addEventListener("toggle", refreshStats);

  function showCounts() {
    refreshStats();
    const days = retention > 0 ? ` · 保留 ${number(retention)} 天` : "";
    $("meta").textContent = `待审阅 ${number(group.pending)} 条 · 共 ${number(group.count)} 条${days}`;
  }

  async function open(enabled) {
    const ticket = ++generation;
    $("disabled").hidden = enabled;
    $("waiting").hidden = !enabled;
    if (!enabled) {
      $("setup-title").textContent = "群聊审阅尚未开启";
      $("setup").hidden = false;
      return;
    }
    status("正在读取可审阅的群聊…");
    try {
      const data = await request("groups");
      if (ticket !== generation) return;
      if (!Array.isArray(data.groups) || data.groups.some((g) => !g?.id || typeof g.label !== "string")) {
        throw new Error(formatError);
      }
      groups = data.groups;
      retention = data.retention_days;
      if (!groups.length) {
        status();
        $("setup-title").textContent = "暂无可审阅的群聊";
        $("setup").hidden = false;
        return;
      }
      // Only the public label enters the DOM. The group handle stays in memory.
      picker.replaceChildren(...groups.map((g) => element("option", g.label)));
      picker.hidden = workspace.hidden = false;
      group = groups.find((g) => g.id === previousGroup) ?? groups[0];
      picker.selectedIndex = groups.indexOf(group);
      showCounts();
      showMode(false);
    } catch (error) {
      if (ticket === generation) status(`${error.message} 点击「刷新」重试。`, true);
    }
  }

  function showMode(showProfiles) {
    profiles = showProfiles;
    workspace.classList.toggle("profiles", profiles);
    $("records").setAttribute("aria-pressed", String(!profiles));
    $("profiles").setAttribute("aria-pressed", String(profiles));
    $("kind").hidden = $("filter").hidden = $("export").hidden = profiles;
    $("query").placeholder = profiles ? "搜索群友" : "搜索记录";
    $("filters").reset();
    applyFilters();
  }

  function applyFilters() {
    filters = { q: $("query").value.trim() };
    if (!profiles) Object.assign(filters, { kind: $("kind").value, status: $("filter").value });
    loadPage(1);
  }

  function entry(row, i) {
    const li = element("li");
    const top = element("span", null, "review-line");
    top.append(element("b", row.nickname || "群友"));
    if (profiles) {
      top.append(element("span", `${number(row.msg_count)} 条消息`, "muted"));
      li.append(top, element("p", row.notes || "暂无群友印象"), element("time", `${time(row.updated_at)} 更新`, "muted"));
      return li;
    }
    const button = element("button");
    button.type = "button";
    top.append(element("time", time(row.at), "muted"));
    const foot = element("span", null, "review-line muted");
    const state = row.approved ? "已批准" : reviewed(row) ? "已审阅" : "待审阅";
    const scores = [row.decision_score && `决策 ${row.decision_score}`, row.reply_score && `回复 ${row.reply_score}`];
    foot.append(element("span", [kinds[row.kind], ...scores].filter(Boolean).join(" · ")),
      element("span", state, row.approved ? "approved" : reviewed(row) ? "" : "pending"));
    button.append(top, element("span", row.text || row.caption || "（无文字）", "review-snippet"), foot);
    button.addEventListener("click", async () => {
      if (index === i && current) return focusReader();
      if (await canChange()) select(i, true);
    });
    li.append(button);
    return li;
  }

  async function loadPage(nextPage, selectIndex = null, notice = "") {
    clearDetail();
    const ticket = generation;
    page = nextPage;
    items = [];
    list.replaceChildren();
    $("pages").hidden = $("empty").hidden = $("export").disabled = true;
    $("total").textContent = profiles ? "群友" : "审阅记录";
    status(notice || (profiles ? "正在读取群友印象…" : "正在读取审阅记录…"));
    try {
      const data = await request(profiles ? "profiles" : "list", { group: group.id, ...filters, page, size });
      if (ticket !== generation) return;
      if (!Array.isArray(data.items) || !Number.isInteger(data.total)) throw new Error(formatError);
      total = data.total;
      const pages = Math.max(1, Math.ceil(total / size));
      if (page > pages) return loadPage(pages, selectIndex, notice);
      items = data.items;
      $("export").disabled = false;
      status(notice);
      $("total").textContent = profiles ? `群友 · ${number(total)} 人` : `记录 · ${number(total)} 条`;
      if (!items.length) {
        const filtered = filters.q || (!profiles && (filters.kind !== "all" || filters.status !== "all"));
        $("empty-text").textContent = filtered ? "没有符合条件的结果" : profiles ? "本群暂无群友印象" : "本群暂无审阅记录";
        $("reset").hidden = !filtered;
        $("empty").hidden = false;
        return;
      }
      $("pages").hidden = pages === 1;
      $("page").textContent = `${number(page)} / ${number(pages)}`;
      $("prev-page").disabled = page === 1;
      $("next-page").disabled = page === pages;
      list.replaceChildren(...items.map(entry));
      list.scrollTop = 0;
      if (!profiles && (selectIndex !== null || !narrow.matches)) {
        select(Math.min(selectIndex ?? 0, items.length - 1), selectIndex !== null);
      }
    } catch (error) {
      if (ticket === generation) status(`${notice} ${error.message} 点击「刷新」重试。`, true);
    }
  }

  function showExchange(row) {
    const message = element("div", null, "review-message");
    const line = element("div", null, "review-line");
    line.append(element("h2", row.nickname || "群友"), element("time", time(row.at), "muted"));
    message.append(line);
    if (row.quote) message.append(element("blockquote", row.quote));
    message.append(element("p", row.text || "（无文字）"));
    if (row.caption) message.append(element("p", `图注 · ${row.caption}`, "muted"));
    const answer = element("div", null, "review-message answer");
    const heading = element("div", null, "review-line");
    const labels = new Set([kinds[row.kind], row.stage, modes[row.mode], row.reason]);
    const unsent = row.kind === "silent" && ["已撤销", "未发出"].includes(row.stage);
    if (unsent) {
      labels.add(row.decision?.["起草状态"] || (row.draft && "草稿"));
      const request = row.trace?.requests;
      if (request) labels.add(request.tokens ? `已报告 ${number(request.tokens)} Token` : "用量未返回");
    }
    heading.append(element("b", "小绘"), element("span", [...labels].filter(Boolean).join(" · "), "muted"));
    answer.append(heading, element("p", row.reply || (unsent && row.draft) || "没有发出回复", row.reply ? "" : "muted"));
    $("exchange").replaceChildren(message, answer);

    const context = row.context ?? [];
    $("context").open = $("basis").open = false;
    $("context").hidden = !context.length;
    $("context-count").textContent = `${context.length} 条`;
    $("thread").scrollTop = $("facts").scrollTop = 0;
    $("thread").replaceChildren(...context.map((turn) => {
      const li = element("li", null, turn.focus ? "focus" : "");
      const meta = element("div", null, "review-line muted");
      meta.append(element("b", turn.nickname || "群友"), element("time", time(turn.at)));
      if (turn.focus) meta.prepend(element("span", "本条"));
      li.append(meta, element("p", turn.text || "（无文字）"));
      if (turn.reply) li.append(element("p", `小绘 · ${turn.reply}`, "reply"));
      return li;
    }));
    const facts = $("facts");
    function fact(label, value) {
      if (value == null || value === "" || typeof value === "object") return;
      if (typeof value === "boolean") value = value ? "是" : "否";
      facts.append(element("dt", label), element("dd", value));
    }
    fact("起草内容", row.draft);
    fact("回复模型", row.model);
    fact("识图模型", row.vision_model);
    fact("联网检索", row.search);
    fact("提示词版本", row.prompt_version);
    fact("依据", row.evidence);
    const keys = { action: "动作", reason: "原因", score: "分数", mode: "模式", confidence: "置信度" };
    for (const [key, value] of Object.entries(row.decision ?? {})) {
      if (/(^|_)(id|umo|uid)$/i.test(key)) continue;
      fact(Object.hasOwn(keys, key) ? keys[key] : key, value);
    }
    $("basis").hidden = !facts.childElementCount;
  }

  function focusReader() {
    $("position").focus({ preventScroll: true });
    reader.scrollIntoView({ block: "start" });
  }

  async function select(i, focus) {
    clearDetail();
    const ticket = generation;
    index = i;
    const id = items[i].id;
    const position = (page - 1) * size + i + 1;
    $("progress").textContent = `第 ${number(position)} / ${number(total)} 条`;
    $("prev").disabled = position === 1;
    $("next").disabled = position === total;
    reader.hidden = $("detail-state").hidden = false;
    $("detail-state").textContent = "正在读取详情…";
    workspace.classList.add("reading");
    const active = list.children[i].firstElementChild;
    active.setAttribute("aria-current", "true");
    if (focus) {
      active.scrollIntoView({ block: "nearest" });
      focusReader();
    }
    try {
      const { item } = await request("detail", { group: group.id, id });
      if (ticket !== generation) return;
      if (item?.id !== id || item.revision == null) throw new Error(formatError);
      showExchange(item);
      populate(item);
      $("detail-state").hidden = true;
      $("detail").hidden = false;
    } catch (error) {
      if (ticket === generation) $("detail-state").textContent = `${error.message} 重新选择这条记录或点击「刷新」重试。`;
    }
  }

  // Native radio groups handle Tab and arrow keys. Zero explicitly clears a rating.
  for (const key of ["decision", "reply"]) {
    const scale = $(`${key}-score`);
    for (let value = 0; value <= 5; value++) {
      const label = element("label");
      const input = element("input");
      input.type = "radio";
      input.name = `${key}_score`;
      input.value = String(value);
      input.setAttribute("aria-label", value ? `${value} 分` : "未评分");
      label.append(input, element("span", value || "未评"));
      scale.append(label);
    }
    scale.addEventListener("keydown", (event) => {
      if (!/^[0-5]$/.test(event.key) || event.altKey || event.ctrlKey || event.metaKey) return;
      event.preventDefault();
      const input = scale.children[Number(event.key)].firstElementChild;
      input.focus();
      input.click();
    });
  }

  function values() {
    return {
      decision_score: Number(editor.elements.decision_score.value),
      reply_score: Number(editor.elements.reply_score.value),
      preferred: $("skip").checked ? "SKIP" : $("preferred").value,
      note: $("note").value,
      approved: $("approved").checked,
    };
  }

  function populate(row) {
    current = row;
    editor.elements.decision_score.value = String(row.decision_score || 0);
    editor.elements.reply_score.value = String(row.reply_score || 0);
    $("reply-hint").textContent = row.reply ? "说得怎么样" : "没开口可不评";
    $("skip").checked = row.preferred?.toUpperCase() === "SKIP";
    $("preferred").value = $("skip").checked ? "" : row.preferred || "";
    syncPreferred();
    $("note").value = row.note || "";
    $("approved").checked = Boolean(row.approved);
    baseline = JSON.stringify(values());
    dirty = $("export").disabled = false;
    $("save").disabled = true;
    feedback(row.approved ? "已批准导出" : reviewed(row) ? "已审阅" : "待审阅");
  }

  function syncPreferred() {
    const field = $("preferred");
    field.disabled = $("skip").checked;
    field.placeholder = field.disabled ? "将保存为 SKIP" : "可选，批准导出时请填写或选旁听";
    $("use-reply").hidden = !current.reply || current.reply.length > field.maxLength;
    $("use-reply").disabled = field.disabled || Boolean(field.value);
  }

  $("use-reply").addEventListener("click", () => {
    $("preferred").value = current.reply;
    $("preferred").focus();
    $("preferred").dispatchEvent(new Event("input", { bubbles: true }));
  });
  editor.addEventListener("input", () => {
    syncPreferred();
    dirty = JSON.stringify(values()) !== baseline;
    $("save").disabled = !dirty;
    $("export").disabled = dirty;
    feedback(dirty ? "有未保存的修改" : "没有未保存的修改", dirty);
  });
  editor.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing) {
      event.preventDefault();
      editor.requestSubmit();
    }
  });

  // Freeze the selected group and the submitted values until a write finishes.
  async function runLocked(task) {
    const focus = document.activeElement;
    busy = picker.disabled = workspace.inert = true;
    try {
      await task();
    } finally {
      busy = picker.disabled = workspace.inert = false;
      if (reader.hidden && editor.contains(focus)) $("total").focus();
      else if (focus === $("save") && focus.disabled) $("feedback").focus({ preventScroll: true });
      else focus?.focus({ preventScroll: true });
    }
  }

  function target() {
    return { group: group.id, id: current.id, revision: current.revision };
  }

  editor.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!current || busy || !dirty) return;
    const edits = values();
    if (edits.approved && !edits.preferred.trim()) {
      feedback("批准前请填写期望回复，或勾选「旁听」。", true);
      $("preferred").focus();
      return;
    }
    status();
    feedback("正在保存…");
    runLocked(async () => {
      try {
        const { item } = await request("save", { ...target(), ...edits });
        if (item?.id !== current.id || item.revision == null) throw new Error(formatError);
        group.pending = Math.max(0, group.pending + Number(reviewed(current)) - Number(reviewed(item)));
        showCounts();
        const matches = {
          all: true, pending: !reviewed(item), reviewed: reviewed(item), approved: item.approved,
        };
        if (!matches[filters.status] || filters.q) {
          loadPage(page, index, "反馈已保存，已更新筛选结果。");
          return;
        }
        items[index] = item;
        const li = entry(item, index);
        li.firstElementChild.setAttribute("aria-current", "true");
        list.children[index].replaceWith(li);
        populate(item);
        feedback(item.approved ? "已保存 · 已批准导出" : "反馈已保存");
      } catch (error) {
        feedback(`保存失败，修改已保留。${error.message}`, true);
      }
    });
  });

  $("delete").addEventListener("click", async () => {
    if (!current || busy) return;
    const message = `将永久删除「${group.label}」中 ${time(current.at)} 的审阅记录及反馈，不影响群聊原消息。`;
    if (!await ask("删除这条记录？", message, "确认删除")) return;
    status();
    feedback("正在删除…");
    runLocked(async () => {
      try {
        await request("delete", target());
        group.count--;
        if (!reviewed(current) && group.pending) group.pending--;
        showCounts();
        loadPage(page, null, "记录已删除。");
      } catch (error) {
        feedback(`删除失败。${error.message}`, true);
      }
    });
  });

  $("export").addEventListener("click", () => {
    if (dirty || busy) return;
    status("正在整理本群已批准的记录…");
    runLocked(async () => {
      const link = $("download");
      try {
        const { jsonl, count } = await request("export", { group: group.id });
        if (typeof jsonl !== "string" || !Number.isInteger(count)) throw new Error(formatError);
        if (!count) return status("本群暂无已批准的记录。请先填写期望回复或选择旁听，勾选批准并保存。");
        // bridge.download uses GET. Keep the POST result local and download on a user gesture.
        link.href = URL.createObjectURL(new Blob([jsonl], { type: "application/x-ndjson;charset=utf-8" }));
        link.download = `星空板-已批准-${new Date().toISOString().slice(0, 10)}.jsonl`;
        status();
        await ask(`导出 ${number(count)} 条已批准记录`, `包含「${group.label}」的全部已批准记录，不受筛选条件影响。文件可能含群聊内容，请妥善保管。`);
      } catch (error) {
        status(`导出失败。${error.message}`, true);
      } finally {
        if (link.href) URL.revokeObjectURL(link.href);
        link.removeAttribute("href");
      }
    });
  });

  picker.addEventListener("change", async () => {
    const next = groups[picker.selectedIndex];
    if (!await canChange()) {
      picker.selectedIndex = groups.indexOf(group);
      return;
    }
    group = next;
    showCounts();
    showMode(profiles);
  });
  for (const mode of ["records", "profiles"]) {
    $(mode).addEventListener("click", async () => {
      const next = mode === "profiles";
      if (profiles !== next && await canChange()) showMode(next);
    });
  }
  async function filter(event) {
    event.preventDefault();
    if (await canChange()) return applyFilters();
    $("kind").value = filters.kind || "all";
    $("filter").value = filters.status || "all";
    $("query").value = filters.q;
  }
  $("filters").addEventListener("submit", filter);
  $("kind").addEventListener("change", filter);
  $("filter").addEventListener("change", filter);
  $("reset").addEventListener("click", () => showMode(profiles));
  for (const [name, step] of [["prev", -1], ["next", 1]]) {
    $(`${name}-page`).addEventListener("click", async () => {
      if (await canChange()) loadPage(page + step);
    });
    $(name).addEventListener("click", async () => {
      if (!await canChange()) return;
      const next = index + step;
      if (next < 0 || next >= items.length) loadPage(page + step, step < 0 ? size - 1 : 0);
      else select(next, true);
    });
  }
  $("back").addEventListener("click", async () => {
    if (!await canChange()) return;
    const previous = list.children[index].firstElementChild;
    clearDetail();
    previous.focus();
  });
  return { open, leave };
}
