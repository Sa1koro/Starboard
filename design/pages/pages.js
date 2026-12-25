/* 星空板四个页面 · 页面脚本
   只做三件事：拿数据，摆到页面上，响应点击。零件怎么画在设计系统里。
   数据只从一个口子进来：API.post(名字, 内容)。接在 AstrBot 面板上时它是 live.js 里的 StarboardAPI，
   单独打开静态稿时是 demo-data.js 里的 StarboardDemo，两边返回的形状一样（见 demo-data.js 开头）。
   所有文字都用 textContent 放进去，不拼 HTML。 */
(function () {
  "use strict";

  var SB = window.Starboard, API = window.StarboardAPI || window.StarboardDemo;
  var app = document.getElementById("app");
  var menu = document.getElementById("menu");
  var dlg = document.getElementById("dialog");
  var roomBtn = document.getElementById("room");
  var reloadBtn = document.getElementById("reload");
  var MEMBERS = 12;                                   // 一页几位引航者
  var LORE_SIZE = 30;                                 // 设定库一页几个条目

  var S = {
    boot: null, snap: null, at: 0, room: 0, page: "", sig: "",
    home: { list: "", route: "", live: false },
    patrol: { tab: "records", kind: "all", status: "all", model: "", mode: "", size: 30, q: "", page: 1, id: 0, items: [], total: 0, flash: "", pages: 1, news: 0, sig: "", cmp: "", live: false, retell: null },
    chips: { tab: "members", q: "", sort: "recent", page: 1, who: "", dpage: 1, sig: "" },
    atlas: { tab: "entries", cat: "超弦体", q: "", page: 1, title: "星绘", tcat: "超弦体", aq: "", apage: 1, probe: "小绘，守护星芒冷却要多久", view: null }
  };

  /* ───────── 拿数据 ───────── */

  // 所有请求都从这里走。后端答的是 {ok: true, …} 或者 {ok: false, error: "…"}，不成功的一律变成 Error，交给用它的地方去说
  function call(name, body) {
    return API.post(name, body).then(function (res) {
      if (!res || res.ok !== true) throw new Error(res && res.error || "没有读到数据");
      return res;
    });
  }
  // 面板的桥不能取消请求。同一块地方连着问了两次，只认后问的那一次，先问的晚回来也不画
  var turns = {};
  function latest(key) {
    var n = turns[key] = (turns[key] || 0) + 1;
    return function () { return turns[key] === n; };
  }

  /* ───────── 小工具 ───────── */

  function $(sel, root) { return (root || app).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || app).querySelectorAll(sel)); }
  function slot(name) { return $('[data-slot="' + name + '"]'); }

  // el("li.sb-row.is-live", {属性}, 子节点)。text 是文字，on 是事件，值为 true 的属性只写名字
  function el(sel, props, kids) {
    var parts = sel.split("."), node = document.createElement(parts[0] || "div"), k, e;
    if (parts.length > 1) node.className = parts.slice(1).join(" ");
    for (k in (props || {})) {
      if (props[k] == null || props[k] === false) continue;
      if (k === "text") node.textContent = props[k];
      else if (k === "on") for (e in props.on) node.addEventListener(e, props.on[e]);
      else node.setAttribute(k, props[k] === true ? "" : props[k]);
    }
    return add(node, kids);
  }
  function add(node, kids) {
    if (kids == null || kids === false) return node;
    if (!Array.isArray(kids)) kids = [kids];
    kids.forEach(function (k) {
      if (k == null || k === false || k === "") return;
      if (Array.isArray(k)) add(node, k);
      else node.appendChild(typeof k === "object" ? k : document.createTextNode(String(k)));
    });
    return node;
  }
  function fill(node, kids) { node.textContent = ""; return add(node, kids); }

  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function comma(n) { return String(n || 0).replace(/\B(?=(\d{3})+(?!\d))/g, ","); }
  function kilo(n) { return n >= 1000 ? (n / 1000).toFixed(1) + "K" : String(n || 0); }
  function num(text, small) { return el("span.sb-num" + (small ? ".is-sm" : ""), { "data-digits": String(text) }); }
  function first(text) { return (Array.from ? Array.from(String(text || "")) : String(text || "").split(""))[0] || "?"; }   // 昵称的头一个字。表情占两个码位，不能用 charAt
  function clock(ts, sec) {
    var d = new Date(ts * 1000);
    return pad(d.getHours()) + ":" + pad(d.getMinutes()) + (sec ? ":" + pad(d.getSeconds()) : "");
  }
  function monthDay(ts) { var d = new Date(ts * 1000); return pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
  function dayStart(ts) { var d = new Date(ts * 1000); d.setHours(0, 0, 0, 0); return d.getTime() / 1000; }
  function dayName(ts) {
    var gap = Math.round((dayStart(S.snap.now) - dayStart(ts)) / 86400);
    return gap === 0 ? "今天" : gap === 1 ? "昨天" : gap === 2 ? "前天" : monthDay(ts);
  }
  var DAY_EN = { "今天": "Today", "昨天": "Yesterday", "前天": "2 days ago" };
  function when(ts) { var d = dayName(ts); return (d.length === 2 ? d + " " : monthDay(ts) + " ") + clock(ts); }
  function lasted(sec) { var h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60); return (h ? h + " 小时 " : "") + m + " 分"; }
  function wait(sec) { return sec < 60 ? Math.max(1, Math.round(sec)) + " 秒" : sec < 3600 ? Math.ceil(sec / 60) + " 分钟" : lasted(sec); }
  function took(ms) { return ms < 100 ? "<0.1 s" : ms >= 10000 ? Math.round(ms / 1000) + " s" : Math.round(ms / 100) / 10 + " s"; }
  function leftOf(ts) {
    if (!ts) return "一直记着";
    var d = Math.ceil((ts - S.snap.now) / 86400);
    return d <= 0 ? "今天到期" : "还有 " + d + " 天";
  }
  // 后端现在几点。总览是早先读的，照它给的时刻加上这边过去的时间
  function nowTs() { return S.snap.now + (Date.now() - S.at) / 1000; }
  /* 现在在哪一页、钉着哪条记录，记在 addr 里，写法和地址里 # 后面的部分一样。
     地址只是照着它抄一份（不留历史）：沙盒里、内嵌预览里地址不一定改得动，改不动页面也照常。 */
  var addr = location.hash;
  function setHash(hash) {
    if (addr === hash) return;
    addr = hash;
    try { history.replaceState(null, "", hash); } catch (e) { try { location.hash = hash; } catch (e2) { /* 地址没跟上，不要紧 */ } }
  }

  /* 认识的昵称。一句话里出现了也包起来，这样「遮住昵称」能一起遮。
     进一间分所先向后端要一份这里出现过的昵称（见 names），所以正文里提到谁，不用等翻到他那一条才认得。
     两个字以上的名字出现在哪都算；只有一个字的太容易撞上别的词，前面带 @ 才算，@ 本身不遮。长的名字先认 */
  var NAMES = [], KNOWN = Object.create(null), FINDER = null;
  function learn(list) {
    var fresh = false;
    list.forEach(function (n) { if (n && typeof n === "string" && !KNOWN[n]) { KNOWN[n] = true; NAMES.push(n); fresh = true; } });
    if (!fresh) return;
    NAMES.sort(function (a, b) { return b.length - a.length; });
    FINDER = new RegExp(NAMES.map(function (n) {
      return (first(n) === n ? "@" : "") + n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    }).join("|"), "g");
  }
  function who(text) { return el("span.sb-name", { text: text }); }
  function say(text) {
    var out = [], rest = String(text == null ? "" : text), at = 0, m, i, hit;
    if (!FINDER) return rest ? [rest] : out;
    FINDER.lastIndex = 0;
    while ((m = FINDER.exec(rest))) {
      hit = m[0]; i = m.index;
      if (!KNOWN[hit]) { hit = hit.slice(1); i += 1; }   // 一个字的名字是连着前面的 @ 认出来的
      if (i > at) out.push(rest.slice(at, i));
      out.push(who(hit));
      at = i + hit.length;
    }
    if (at < rest.length) out.push(rest.slice(at));
    return out;
  }

  function sec(title, en, aside, body) {              // 一节：分节标题 + 内容
    return el("section.sb-sec", null, [
      el("div.sb-sec-head", null, [el("h2", { text: title }), el("i.sb-en", { text: en }), el("span.sb-sec-rule"), aside ? el("span.sb-sec-aside", null, aside) : null]),
      body
    ]);
  }
  function emptyBox(text, more) {
    return el("div.sb-empty", null, [el("span.sb-empty-mark", { "aria-hidden": "true" }), el("p", { text: text }), more ? el("p.pg-empty-more", { text: more }) : null]);
  }
  function kv(facts) {                                // facts：[{k, v, long, fault, node}]。值里提到的昵称也要能遮住，所以过一遍 say
    return el("dl.sb-kv", null, facts.filter(Boolean).map(function (f) {
      return el("div" + (f.long ? ".is-long" : "") + (f.fault ? ".is-fault" : ""), null, [el("dt", { text: f.k }), el("dd", null, f.node || [say(f.v), f.small ? el("small", { text: f.small }) : null])]);
    }));
  }
  function fillKv(node, facts) { fill(node, Array.prototype.slice.call(kv(facts).children)); }
  function state(kind, text, bare) { return el("span.sb-state" + (bare ? ".is-bare" : ""), { "data-state": kind, text: text }); }
  function bars(node, rows) {                         // rows：[[名字, 数]]
    var top = Math.max.apply(null, rows.map(function (r) { return r[1]; }).concat([1]));
    fill(node, rows.map(function (r) {
      return el("li", { style: "--v:" + Math.round(r[1] / top * 1000) / 10 }, [el("span", { text: r[0] }), el("i"), el("b", { text: comma(r[1]) })]);
    }));
  }
  var WIDE = [4.2, 2.5, 2, 2.2];
  function stats(node, items) {                       // items：[[名字, 英文, 数]]，最多四个。和上回一样就不重摆
    var top = items[0][2] || 1, sig = JSON.stringify(items), was = node.sbVals || [];
    if (node.sbSig === sig) return;
    node.sbSig = sig;
    node.sbVals = items.map(function (it) { return it[2] || 0; });
    fill(node, items.map(function (it, i) {
      var n = num(comma(it[2]));
      SB.count(n, was[i] || 0, it[2] || 0);           // 从上一回的数到这一回的；头一回从零数起
      return el("li" + (i === items.length - 1 ? ".is-end" : ""), { style: "--w:" + WIDE[i] + ";--share:" + Math.round((it[2] || 0) / top * 1000) / 1000 },
        [el("b", { text: it[0] }), el("i.sb-en", { text: it[1] }), n]);
    }));
  }
  function pager(node, text, page, pages, go) {
    function btn(label, to, off, name) {
      return el("button", { type: "button", "aria-label": name, disabled: off, on: { click: function () { go(to); } } }, label);
    }
    var had = node.contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") : "";
    fill(node, [el("span", { text: text }), pages > 1 ? el("div.sb-pager", null, [btn("‹", page - 1, page <= 1, "上一页"), num(page + " / " + pages, true), btn("›", page + 1, page >= pages, "下一页")]) : null]);
    // 焦点留在刚按的那个方向上；它翻到头变灰了，才换到另一个（两个写进一个选择器的话，取到的总是排在前面的「上一页」）
    if (had && !refocus(node, 'button[aria-label="' + had + '"]:not([disabled])')) refocus(node, "button:not([disabled])");
  }
  // 重画以后，原来按着的那个按钮已经不在了，把焦点放回它的替身上
  function refocus(node, sel) { var b = node.querySelector(sel); if (b) b.focus(); return !!b; }
  // 选中的那一行不在视野里，就把左边那一列滚过去（只滚这一列，不动整页）
  function reveal(list) {
    var row = list.querySelector(".is-selected"), side = list.closest(".sb-split-side");
    if (!row || !side || side.scrollHeight <= side.clientHeight) return;
    var a = row.getBoundingClientRect(), b = side.getBoundingClientRect();
    if (a.top < b.top + 8) side.scrollTop -= b.top + 8 - a.top;
    else if (a.bottom > b.bottom - 8) side.scrollTop += a.bottom - b.bottom + 8;
  }
  function tabs(name, current) {
    $$('[data-tabs="' + name + '"] button').forEach(function (b) {
      var on = b.getAttribute("data-tab") === current;
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-selected", String(on));
    });
    $$('[data-panel^="' + name + ':"]').forEach(function (p) { p.hidden = p.getAttribute("data-panel") !== name + ":" + current; });
  }
  function chips(node, items, current, pick) {        // items：[[值, 名字, 个数, 提示]]。和上回一样就不重摆
    var had = node.contains(document.activeElement), sig = JSON.stringify([items, current]);
    if (node.sbSig === sig) return;
    node.sbSig = sig;
    fill(node, items.map(function (it) {
      var on = it[0] === current;
      return el("button" + (on ? ".is-on" : ""), { type: "button", role: "radio", "aria-checked": String(on), tabindex: on ? "0" : "-1", title: it[3] || null, on: { click: function () { pick(it[0]); } } },
        [it[1], it[2] == null ? null : el("small", { text: comma(it[2]) })]);
    }));
    if (had) refocus(node, ".is-on");
  }
  function ask(opt) {                                 // 确认框。返回一个 Promise，点了确认是 true。沙盒里没有 confirm()，所以用 <dialog>
    fill(dlg, el("form", { method: "dialog" }, [
      el("h3", { text: opt.title }), opt.text ? el("p", null, opt.text) : null, opt.body ? el("div.sb-dialog-body", null, opt.body) : null,
      el("div.sb-btn-row", null, [
        el("button.sb-btn", { type: "submit", value: "no" }, el("span", { text: opt.no || "取消" })),
        opt.yes ? el("button.sb-btn.is-primary", { type: "submit", value: "yes" }, el("span", { text: opt.yes })) : null
      ])
    ]));
    dlg.classList.toggle("is-wide", !!opt.wide);
    dlg.returnValue = "";
    dlg.showModal();
    return new Promise(function (done) {
      dlg.addEventListener("close", function closed() { dlg.removeEventListener("close", closed); done(dlg.returnValue === "yes"); });
    });
  }
  function sorry(title, e) { return ask({ title: title, text: e && e.message || "没有成功", no: "关上" }); }

  /* ───────── 名字对照 ───────── */

  var STAGE = { observed: "听到", views: "想接话", planner: "判断", requests: "起草", recheck: "复核", posted: "主动开口", direct: "点名", followups: "续聊", greetings: "问候",
                cancelled: "撤销", skipped: "旁听", muted: "静默", repeat: "去重", vision: "显影", search: "天文望远镜", send: "发出", digest_ok: "意识海", digest_failed: "意识海" };
  // 总览里「最近的环节」带的是后端的中文名，对回上面的环节
  var HEARD = { "想接话": "views", "判断": "planner", "起草": "requests", "主动开口": "posted", "点名": "direct", "续聊": "followups", "问候": "greetings", "静默": "muted",
                "撤销": "cancelled", "旁听": "skipped", "去重": "repeat", "联网预查": "search", "识图": "vision", "记忆更新": "digest_ok", "摘要未完成": "digest_failed" };
  var HEARD_NOTE = { digest_ok: "整理好了一段话题", digest_failed: "这一段没有整理成", search: "去网上查了一下", vision: "看了一张图" };
  var MODE = { casual: "闲聊", lore: "卡丘", assistant: "认真" };
  var PLANNER = { local: "本地判断", llm: "轻量模型", decision: "判断提供商" };
  // 记录里的「动作」。她自己想接话时，动作就是想接的由头，在 CUE 里
  var ACTION = { direct: "点名", summon: "没带 @ 喊了她一声", followup: "续聊", hush_reply: "被要求安静，答应一声", nod: "简短回应", listen: "旁听", mute: "要求安静", repeat: "刚喊过，又喊了一声" };
  var CUE = { life: "生活分享", care: "关心近况", game: "约游戏", share: "图文分享", unanswered: "等人回答", bridge: "话题交错", fade: "话题积累", busy: "热聊插话", praise: "夸奖或接梗", clarify: "继续追问" };
  var KIND = { all: "全部", chime: "主动开口", direct: "点名", followup: "续聊", near: "想接没接", idle: "旁听", silent: "没开口" };
  var STATUS = { pending: ["wait", "待复盘"], reviewed: ["on", "已复盘"], approved: ["star", "已批准"] };
  var FACT = { base: "长期印象", fact: "事实", preference: "偏好", trend: "近况", joke: "群梗" };
  var MAJOR = ["vision", "views", "planner", "search", "requests"];   // 这几环的细节默认展开，别的点一下再看
  var JUDGE_FAULT = ["判断服务未配置", "判断失败", "格式无效", "超时", "无法解析结果"];
  var WHY = { "内容不足": "这句没有通过本地搭话判断", "在回复别人": "根据提及或引用关系，判断为在回群友", "纯表情": "只有一个表情", "发言冷却": "还没到下次主动搭话的时间",
              "未进入主动搭话候选": "结合消息内容、近期群聊和查看频率，这句没进入候选", "简短附和": "这句像是简短附和", "话题收尾": "这段聊天已经收尾",
              "技术话题不主动插话": "本地规则跳过了技术或装机话题", "提到名字但未触发对话": "提到了名字，没匹配到点名或续聊",
              "保持旁听": "判断下来不用接", "静默期": "有人让她安静，这段时间只听不说", "要求安静": "有人让她安静", "简短回应": "只是冲她笑了一下，不用回",
              "主动次数上限": "过去一小时主动起草已到上限，放弃和失败也计入", "判断次数上限": "判断次数已到上限", "未配置搭话模型": "没有配搭话模型，她没法主动开口",
              "搭话与主模型不一致": "搭话模型和这个会话的对话模型不是同一个，设置里又没有允许分开用", "会话或权限变化": "等的时候，这个会话不让她说话了",
              "后续消息已到": "群里已经有了新消息", "内容过于相似": "写出来的和刚说过的太像，没有发", "没有合适的接法": "写出来的话不合适，没有发",
              "未接续上轮": "不算接着刚才那段对话", "未取得图注": "图没有显出来，不知道画的是什么" };
  var LOST = "后面没有记录了。可能是模型没有回、被别的插件接走了，或者中间重启过";

  function statusOf(r) {
    if (r.approved) return "approved";
    return r.decision_score || r.reply_score || r.note || r.preferred ? "reviewed" : "pending";
  }
  /* 一条记录是不是还在路上。stage 停在半路、又没有回复的，三分钟以内算「还在走」，更早的算「断在这一环」。
     有人 @ 她但这一句不用回（在回复别人、只是笑了一下）的，记录也停在「待回复」，那不算断。 */
  var OPEN = { "等待": "views", "待回复": "requests", "已请求": "requests", "已生成": "send", "已起草": "posted" };
  var CALLED = ["点名", "续聊", "要求安静", "问候"];
  function passedBy(r) { return r.kind !== "silent" && r.stage === "待回复" && CALLED.indexOf(r.reason) < 0; }
  function openOf(r) { return r.reply || passedBy(r) ? "" : OPEN[r.stage] || ""; }
  function nowOf(r) { return nowTs() - r.at < 180 ? openOf(r) : ""; }
  function lostOf(r) { return nowTs() - r.at < 180 ? "" : openOf(r); }
  // 一条记录在列表里挂哪个环节的标签
  function tagOf(r) {
    var now = nowOf(r);
    if (now) return now;
    if (passedBy(r)) return "skipped";
    if (r.kind === "chime") return "posted";
    if (r.kind === "direct") return r.reason === "问候" ? "greetings" : "direct";
    if (r.kind === "followup") return "followups";
    if (r.stage === "已撤销") return "cancelled";
    if (r.reason === "内容过于相似" || r.reason === "重复追问") return "repeat";
    if (r.reason === "静默期" || r.reason === "要求安静") return "muted";
    return r.stage === "旁听" ? "skipped" : "views";    // 想过要接、最后没接的，挂「想接话」
  }

  /* 一句话走过了哪几环。后端按一条记录存，不按环节存，这里是照记录上的字段推出来的：
     stage 说它停在哪，decision 里有当时的得分和没发的原因，有模型名就说明已经交给模型写过。
     每一环用了多久、花了多少，在 trace 里（xiaohui/trace.py）。早先的记录没有，那就不显示。 */
  function pathOf(d) {
    var dec = d.decision || {}, trace = d.trace || {}, steps = [];
    var live = nowOf(d), lost = lostOf(d), action = dec["动作"], out = dec["未发原因"] || "";
    var spent = (dec["输入未缓存"] || 0) + (dec["输入缓存"] || 0) + (dec["输出"] || 0);
    var judged = !!dec["判断方式"] && dec["判断方式"] !== "local";         // 用模型判断，才有「判断」这一环
    var wrote = !!(d.model || dec["模型依据"] || trace.requests || d.draft);
    var way = fact("判断方式", PLANNER[dec["判断方式"]] || dec["判断方式"]);
    function fact(k, v, long) { return v === "" || v == null || v === false ? null : { k: k, v: String(v), long: !!long }; }
    function step(key, st, note, sum, facts) {
      var t = trace[key] || {};
      var s = { key: key, name: STAGE[key], state: st, note: note || "", sum: sum || "", facts: (facts || []).filter(Boolean),
                time: t.ms != null ? took(t.ms) : "", cost: t.tokens ? comma(t.tokens) + " 弦能" : "",
                open: st === "fault" || st === "now" || MAJOR.indexOf(key) >= 0 };
      steps.push(s);
      return s;
    }
    function quiet(why, more) {                        // 没有开口，到这里为止
      var muted = why === "静默期" || why === "要求安静";
      step(muted ? "muted" : "skipped", "done", why || "没有接", WHY[why] || why || "这一句不接", [fact("原因", why)].concat(more || []));
    }
    function verdict(sum, st, name, more) {            // 判断这一环：怎么判的、花了多少在 trace 里
      step("planner", st || "done", name, sum, [way, trace.planner && fact("她的意思", trace.planner.note)].concat(more || []));
    }
    function draft(bad) {
      var now = live === "requests", gone = lost === "requests";
      var result = dec["起草状态"] || (d.stage === "已撤销" && !d.draft ? "没有留下正文" : "写好了");
      var s = step("requests", bad ? "fault" : now ? "now" : gone ? "todo" : "done", bad || (now ? "进行中" : gone ? "没有下文" : MODE[d.mode] || result),
        bad ? "没有写成，" + (trace.requests && trace.requests.fault || bad) : now ? "正在写" : gone ? LOST : result, [
          fact("回答口吻", MODE[d.mode]), fact("起草期间新消息", dec["起草期间新消息"]), fact("回复方式", dec["回复方式"]), fact("模型", d.model), fact("模型依据", dec["模型依据"]), fact("配置模型", dec["配置模型"]), fact("提示词版本", d.prompt_version),
          !judged && fact("接话方向", dec["接话方向"], true),
          dec["预注入片段数"] != null && fact("带上的设定", dec["预注入片段数"] + " 段"), fact("取证路径", dec["取证路径"]),
          dec["设定工具请求"] != null && fact("又去翻了设定", dec["设定工具请求"] + " 次"),
          spent && fact("弦能", comma(spent) + "（新输入 " + comma(dec["输入未缓存"] || 0) + "，缓存命中 " + comma(dec["输入缓存"] || 0) + "，输出 " + comma(dec["输出"] || 0) + "）", true),
          fact("给她的依据", d.evidence, true), !d.reply && !showDraft(d) && fact("起草内容", d.draft, true)
        ]);
      if (spent) s.cost = kilo(spent) + " 弦能";
    }

    step("observed", "done", clock(d.at, true), "收到一句话", [fact("时间", monthDay(d.at) + " " + clock(d.at, true)), fact("引用了", d.quote, true)]).meta = clock(d.at, true);
    if (d.caption || d.vision_model || d.reason === "未取得图注") {
      step("vision", d.caption ? "done" : "fault", d.caption ? "看懂了" : "没显出来", d.caption ? "把图变成了一句话" : "没有得到图注",
        [fact("识图模型", d.vision_model), fact("影像所见", d.caption, true)]);
    }

    if (dec["候选得分"] != null) {                    // 没人叫她，她自己想接
      var cue = CUE[action] || "", score = dec["候选得分"], line = dec["开口阈值"], cut = d.stage === "已撤销";
      var waiting = live === "views", stuck = lost === "views";
      step("views", waiting ? "now" : stuck ? "todo" : "done", waiting ? "等待中" : stuck ? "没有下文" : cue || "有话可接",
        "得分 " + score + (score >= line ? "，过了开口线 " : "，没到开口线 ") + line + "。" + (stuck ? LOST : "先等 " + dec["等待秒数"] + " 秒，看有没有别人接"), [
          fact("想接的由头", cue), fact("候选得分", score), fact("开口线", line), fact("打算等", dec["等待秒数"] + " 秒"), fact("实际", trace.views && trace.views.ms != null && "等了 " + wait(trace.views.ms / 1000)),
          fact("群里正热闹", dec["热聊"] ? "是，开口线抬高了" : "否"), fact("参与意愿", dec["参与意愿"]), fact("观察频率", dec["观察频率"])
        ]);
      if (waiting) {                                  // 还在等：后面要走的几环先摆出来
        [judged && "planner", "requests", "posted"].forEach(function (k) { if (k) step(k, "todo", "还没到", ""); });
        return steps;
      }
      if (stuck) return steps;
      if (!wrote) {                                   // 还没交给模型写就停了
        if (cut) {
          if (trace.planner) verdict(trace.planner.note || "判断后撤销", "done", "未起草");
          step("cancelled", "done", d.reason, "起草前撤销", [fact("原因", d.reason)]);
          return steps;
        }
        var bad = JUDGE_FAULT.indexOf(out) >= 0, limit = out === "判断次数上限";
        if (judged && (bad || limit || out === "保持旁听")) {
          var what = trace.planner && trace.planner.fault || out;
          verdict(bad ? "判断没有做成：" + what : limit ? WHY[out] : score < line ? "得分没到开口线，或者判断下来不用接" : "判断下来不用接",
            bad ? "fault" : "done", bad ? what : limit ? "次数用完" : "不用接", [bad && fact("出了什么事", what)]);
          step("skipped", "done", bad ? "没接" : out, bad ? "判断没做成，这一句按旁听处理" : "这一句不接", [fact("原因", out)]);
          return steps;
        }
        quiet(out || d.reason);
        return steps;
      }
      if (judged) verdict("判断下来值得接", "done", "值得接", [fact("接话方向", dec["接话方向"], true)]);
      var broke = !d.reply && (out === "超时" || out === "请求未完成") ? out : "";
      draft(broke);
      if (trace.recheck) step("recheck", "done", "发送前复核", trace.recheck.note, [fact("后来消息", dec["起草期间新消息"])]);
      if (d.reply) step("posted", "done", "已发送", "发到群里了", [fact("状态", d.stage)]);
      else if (live === "posted") step("posted", "now", "正在发", "写好了，正在发出");
      else if (lost === "posted") step("posted", "todo", "没有下文", LOST);
      else if (cut) step("cancelled", "done", d.reason, WHY[d.reason] || d.reason, [fact("原因", d.reason)]);
      else if (broke) step("skipped", "done", "没接", "没有写成，这一句按旁听处理", [fact("原因", out)]);
      else if (out === "内容过于相似") step("repeat", "done", "太像了", WHY[out], [fact("原因", out)]);
      else quiet(out || d.reason);
      return steps;
    }

    if (d.kind !== "silent") {                        // 有人叫她，或者还在刚才那段对话里
      var head = action === "summon" ? "greetings" : d.kind === "followup" ? "followups" : "direct";
      step(head, "done", action === "hush_reply" ? "要求安静" : head === "greetings" ? "喊了她一声" : MODE[d.mode] || "",
        head === "direct" ? "有人叫她" : head === "followups" ? "还在刚才那段对话里，不用再叫名字" : "没带 @ 喊了她一声",
        [fact("动作", ACTION[action] || CUE[action] || action), fact("回答口吻", MODE[d.mode]), fact("接话关系", dec["接话关系"]), fact("间隔消息", dec["间隔消息"]), fact("续聊依据", dec["续聊依据"])]);
      if (trace.planner) verdict("这一句说得含糊，判断下来是在接着跟她说", "done", "是接着聊");
      if (passedBy(d)) { quiet(d.reason); return steps; }
      if (d.search) {
        var parts = d.search.split(" · "), got = /获取到|命中/.test(parts[1] || "");
        step("search", "done", got ? "查到了" : "没查到", "先去网上查了一下", [fact("来源", parts[0]), fact("结果", parts[1]), fact("经过", trace.search && trace.search.note, true)]);
      }
      if (wrote || !d.reply) draft("");               // 现成的那句问候不过模型，就没有起草这一环
      var sending = live === "send", unsent = lost === "send";
      step("send", d.reply ? "done" : sending ? "now" : "todo", d.reply ? "已发送" : sending ? "正在发" : unsent ? "没有下文" : "还没到",
        d.reply ? "发到群里了" : sending ? "写好了，正在发出" : unsent ? LOST : "", [d.reply || unsent ? fact("状态", d.stage) : null]);
      return steps;
    }

    if (trace.planner) {                               // 像是续聊，问过判断模型才决定不接
      var fault = trace.planner.fault || (JUDGE_FAULT.indexOf(d.reason) >= 0 && d.reason);
      if (fault) verdict("判断没有完成，" + fault, "fault", fault);
      else if (trace.planner.note === "接着聊") verdict("判断模型同意续聊", "done", "接着聊");
      else verdict(d.reason || "判断模型选择旁听", "done", "旁听");
    }
    quiet(d.reason, [fact("动作", ACTION[action] || CUE[action] || action)]);
    return steps;
  }

  function routeOf(d, steps) {
    return el("figure.sb-route", null, [
      el("figcaption", null, [who(d.nickname), "：", d.caption ? el("i.sb-pic", { text: "显影" }) : null, say(d.caption || d.text)]),
      el("ol.sb-route-steps", null, steps.map(function (s) {
        return el("li.is-" + s.state, { "data-time": s.time || null, "data-cost": s.cost || null }, [el("b", { text: s.name }), el("small", { text: s.note })]);
      }))
    ]);
  }
  function flowOf(steps) {
    return el("ol.sb-flow", null, steps.map(function (s) {
      var head = [el("b", { text: s.name }), el("span.sb-flow-sum", null, say(s.sum)), el("span.sb-flow-meta", { text: s.meta || [s.time, s.cost].filter(Boolean).join(" · ") })];
      var li = "li" + (s.state === "done" ? "" : ".is-" + s.state);
      if (!s.facts.length) return el(li, null, el("div.sb-flow-head", null, head));
      return el(li, null, el("details", { open: s.open }, [el("summary.sb-flow-head", null, head), el("div.sb-flow-body", null, kv(s.facts))]));
    }));
  }
  function replay(fig, flow, btn) {                   // 回放：上面的回路走到哪一环，下面的流水就亮到哪一条
    var items = Array.prototype.slice.call(flow.children);
    var finals = items.map(function (li) { return li.className; });
    var label = btn.firstChild;
    if (fig.sbStop) { fig.sbStop(); return; }
    label.textContent = "停下";
    SB.replay(fig, { gap: 900, onStep: function (k, over) {
      items.forEach(function (li, j) {
        li.className = over ? finals[j] : j < k ? finals[j].replace(/is-(now|todo)/g, "").trim() : j === k ? "is-now" : "is-todo";
      });
      if (over) label.textContent = "回放";
    } });
  }

  /* ───────── 外壳 ───────── */

  var NO_ROOM = { label: "", tail: "", name: "", room: "", records: 0, pending: 0, quiet_left: 0, override: "auto", digest_failures: 0, memory: null, chat: "", vision: "" };
  function rooms() { return S.boot.rooms; }
  function room() { return rooms()[S.room] || NO_ROOM; }
  function roomId() { return room().room; }           // 记录库里的编号。开了记录、这个账号又看得了的分所才有
  function keyOf(r) { return r.room || r.label; }
  // 开了记录的分所有群名。没开的只有「群 2」这样的编号（重启会重排），后面带上群号的末三位好认
  function nameOf(r) { return r.name || (r.label ? r.label + (r.tail ? " · 尾号 " + r.tail : "") : "分所"); }
  function groupOf(r) { return S.snap.groups.filter(function (g) { return g.label === r.label; })[0] || null; }
  function blank() {                                  // 这次启动以后还没听到这间分所说话：读数全是零
    var hours = [], h = Math.floor(S.snap.now / 3600) * 3600 - 23 * 3600, i;
    for (i = 0; i < 24; i++) hours.push({ at: h + i * 3600, observed: 0, posted: 0 });
    return { counts: {}, reasons: {}, modes: {}, search: {}, images: {}, tokens: {}, events: [], hours: hours };
  }
  // 这间分所为什么看不到记录：[一句话, 多解释一句]
  function noRecords() {
    var rv = S.boot.review;
    if (!rooms().length) return ["还没有分所", "她还没有听到哪个群说话。群里有人说了第一句，这里就会多出一间分所。"];
    if (!rv.enabled) return ["还没有开记录", "在插件设置里打开 enable_review，再把要记的群号填进 review_groups。开之前记得先告诉群友。"];
    if (!rv.permitted) return ["这个后台账号看不了记录", "记录只给插件设置 reviewers 里写明的后台账号看。"];
    return ["这间分所没有开记录", "它的群号不在插件设置的 review_groups 里。要是刚加进去，等她听到这里有人说话就有了。"];
  }
  function firstRoom() {                              // 一进来先看哪间：有记录的优先，再看谁听到的话多
    var best = 0, top = -1;
    rooms().forEach(function (r, i) {
      var g = groupOf(r), v = (r.room ? 1e9 : 0) + (g && g.counts.observed || 0);
      if (v > top) { top = v; best = i; }
    });
    return best;
  }

  function drawShell() {
    var none = !rooms().length;
    fill(slot("room-no"), none ? null : num("NO." + pad(S.room + 1), true));
    slot("room-name").textContent = none ? "还没有" : nameOf(room());
    roomBtn.disabled = none;
    SB.refresh($(".sb-bar"));
  }
  function openMenu() {
    var box = roomBtn.getBoundingClientRect();
    fill(menu, rooms().map(function (r, i) {
      return el("button" + (i === S.room ? ".is-on" : ""), { type: "button", role: "menuitemradio", "aria-checked": String(i === S.room), "data-room": i },
        [num("NO." + pad(i + 1), true), el("span.sb-name", { text: nameOf(r) }), el("small", { text: r.room ? comma(r.records) + " 条记录" : "没有记录" })]);
    }));
    menu.hidden = false;
    menu.style.left = Math.max(8, Math.min(box.left, window.innerWidth - menu.offsetWidth - 8)) + "px";
    menu.style.top = Math.min(box.bottom + 6, window.innerHeight - menu.offsetHeight - 8) + "px";
    roomBtn.setAttribute("aria-expanded", "true");
    SB.refresh(menu);
    (menu.querySelector(".is-on") || menu.firstChild).focus();
  }
  function closeMenu(back) {
    if (menu.hidden) return;
    menu.hidden = true;
    roomBtn.setAttribute("aria-expanded", "false");
    if (back) roomBtn.focus();
  }
  function setRoom(i) {
    if (i === S.room) return;
    S.room = i;
    S.patrol.page = 1; S.patrol.id = 0; S.patrol.kind = "all"; S.patrol.status = "all"; S.patrol.q = ""; S.patrol.model = ""; S.patrol.mode = "";
    S.chips.page = 1; S.chips.who = ""; S.chips.q = ""; S.chips.dpage = 1;
    drawShell();
    setHash("#" + S.page);
    show(S.page);
  }

  var RENDER = { home: renderHome, patrol: renderPatrol, chips: renderChips, atlas: renderAtlas };
  var TITLE = { home: "星庇所", patrol: "锚定巡查", chips: "记忆芯片", atlas: "星图" };
  var mountedPages = [];
  function extensionPages(pages) {
    var entries = pages || [], renderers = window.StarboardPages || {};
    if (JSON.stringify(entries) === JSON.stringify(mountedPages)) return;
    mountedPages.forEach(function (page) {
      if (!Object.prototype.hasOwnProperty.call(renderers, page.id)) return;
      var section = pageOf(page.id), link = $('[data-nav="' + page.id + '"]');
      if (section) section.remove();
      if (link) link.remove();
      delete RENDER[page.id];
      delete TITLE[page.id];
    });
    mountedPages = [];
    entries.forEach(function (page) {
      var id = page.id;
      if (!/^[a-z][a-z0-9_]{0,39}$/.test(id) || RENDER[id] || typeof renderers[id] !== "function") return;
      var content = el("div.pg-panel");
      var section = el("main.sb-main.is-calm", { "data-page": id, hidden: true }, [
        $('[data-slot="oops"]', pageOf("home")).cloneNode(true), content
      ]);
      pageOf("home").parentNode.appendChild(section);
      $(".sb-nav").appendChild(el("a", { href: "#" + id, "data-nav": id }, [
        el("b", { text: page.title }), el("i", { text: page.subtitle })
      ]));
      TITLE[id] = page.title;
      RENDER[id] = function () {
        function request(body) {
          return call("panel", Object.assign({}, body, { action: "extension", page: id }));
        }
        return renderers[id]({ root: content, el: el, fill: fill, request: request });
      };
      mountedPages.push(page);
    });
    if (S.page && !RENDER[S.page]) { S.page = "home"; setHash("#home"); }
  }
  function pageOf(name) { return $('main[data-page="' + name + '"]'); }
  // 重画一页，或者其中一块。期间这一页标成「忙」（样式里过一会儿才变淡，回得快就不闪）；没读到的话，原因写在这一页最上面
  var busy = {}, epoch = 0;                           // epoch：有人动过页面的次数。自己刷新读回来时发现它变了，就不往上摆
  function redraw(name, work, entering) {            // entering：刚换到这一页，大块按位置先后进场（自己刷新、页内重画都不放）
    var page = pageOf(name), oops = $('[data-slot="oops"]', page);
    busy[name] = (busy[name] || 0) + 1;
    epoch += 1;
    page.setAttribute("aria-busy", "true");
    return Promise.resolve().then(function () {
      var doing = (work || RENDER[name])();
      SB.refresh(page);                                // 已经摆上去的先画出来（数字、回路），不等还在路上的那几块
      if (entering) SB.enter(page, ".pg-panel.is-tight,.pg-scroll,.pg-stack");
      return doing;
    }).then(function () { oops.hidden = true; }, function (e) {
      oops.hidden = false;
      $("p", oops).textContent = String(e && e.message || "没有读到数据").replace(/[。.]$/, "") + "。点右上角的刷新再试一次。";
    }).then(function () {
      if (!--busy[name]) page.removeAttribute("aria-busy");
      SB.refresh(page);
      hurry();
    });
  }
  // 悄悄重摆一块：不标「忙」，没读到也不在页面上说（自己刷新用，下一回再试）
  function quietly(name, work) {
    var page = pageOf(name);
    return Promise.resolve().then(function () {
      var doing = work();
      SB.refresh(page);
      return doing;
    }).then(function () { SB.refresh(page); });
  }

  /* 进一间分所各问一次、记到按刷新为止的两样东西：这里出现过的昵称，这个账号在这里没保存的复盘。
     没问到也不拦着页面：昵称就边看边认，草稿就只在这一页开着的时候留着 */
  var ASKED = {};
  function once(what, work) {
    var key = what + ":" + roomId();
    return ASKED[key] || (ASKED[key] = work());
  }
  function names() {
    var id = roomId();
    if (!id) return Promise.resolve();
    return once("names", function () {
      return call("panel", { action: "names", group: id }).then(function (res) { learn(res.names); }, function () {});
    });
  }
  function show(name) {
    var fresh = S.page !== name, moved = fresh && !!S.page;    // moved：从别的页换过来的。头一回打开不算，那时候幕布拉开就是进场
    S.page = name;
    slot("boot").hidden = true;
    $$("main[data-page]").forEach(function (m) { m.hidden = m.getAttribute("data-page") !== name; });
    $$(".sb-nav a").forEach(function (a) {
      var on = a.getAttribute("data-nav") === name;
      a.classList.toggle("is-on", on);
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    document.title = TITLE[name] + " · 星空板";
    if (fresh) window.scrollTo(0, 0);
    return redraw(name, null, moved);
  }
  function parse() {
    var m = /^#([a-z][a-z0-9_]*)(?:\/(\d+))?$/.exec(addr);
    if (m && !Object.prototype.hasOwnProperty.call(RENDER, m[1])) m = null;
    return { page: m ? m[1] : "home", id: m && m[2] ? Number(m[2]) : 0 };
  }
  function route() {
    if (!S.boot) return;
    var r = parse();
    if (r.page === "patrol" && r.id) {
      if (S.page !== "patrol") { S.patrol.id = r.id; show("patrol"); }
      else if (r.id !== S.patrol.id) redraw("patrol", function () { return pick(r.id); });
      return;
    }
    if (r.page !== S.page) show(r.page);
  }
  /* 页内跳转：自己换页，不交给浏览器去跳 #。有两个原因：
     面板把插件页关在沙盒里，有的环境不让沙盒里的页面自己跳；再就是每跳一次「后退」里多留一格，
     复盘时连着看几十条记录，要按几十下后退才出得去。 */
  function jump(hash) { setHash(hash); route(); }

  /* ───────── 星庇所 · 总览 ───────── */

  function rowOf(r, selected) {                       // 记录列表里的一行
    var tag = tagOf(r), st = statusOf(r);
    return el("li.sb-row" + (nowOf(r) ? ".is-live" : "") + (selected ? ".is-selected" : ""), { "data-id": r.id }, [
      el("span.sb-tag", { "data-stage": tag, text: STAGE[tag] }),
      el("b.sb-row-who.sb-name", { text: r.nickname }),
      el("span.sb-row-text", null, [r.caption ? el("i.sb-pic", { text: "显影" }) : null, say(r.caption || r.text)]),
      DRAFTS[draftKey(r.id)] ? state("wait", "没保存", true) : lostOf(r) ? state("fault", "没有下文", true) : st === "pending" ? null : state(STATUS[st][0], STATUS[st][1], true),
      el("time", { text: clock(r.at) }),
      el("i.sb-row-mark", { "aria-hidden": "true" }),
      el("a.sb-row-hit", { href: "#patrol/" + r.id, "aria-label": "看这一条：" + clock(r.at) + " " + STAGE[tag] })
    ]);
  }
  function eventRow(e) {                              // 没开记录的分所只有这个：环节和原因，没有昵称和原话
    var key = HEARD[e.stage] || "";
    return el("li.sb-row", null, [el("span.sb-tag", { "data-stage": key || null, text: STAGE[key] || e.stage }),
      el("span.sb-row-text", { text: e.reason && e.reason !== e.stage ? e.reason : HEARD_NOTE[key] || "" }),
      el("time", { text: clock(e.at) }), el("i.sb-row-mark", { "aria-hidden": "true" })]);
  }
  function groupHead(name, shown, total) {
    return el("div.sb-group", null, [el("b", { text: name }), el("i.sb-en", { text: DAY_EN[name] || "" }), el("span.sb-group-fill"),
      el("span.sb-count", null, [num(shown), total == null ? null : num("/" + comma(total), true)])]);
  }
  function listOf(node, items, total, selected, row) {     // 按天分组。row 不给就画记录行
    var out = [], day = "", rows = null, first = true;
    items.forEach(function (r) {
      var name = dayName(r.at);
      if (name !== day) {
        day = name;
        rows = el("ul.sb-rows");
        out.push(groupHead(name, items.filter(function (x) { return dayName(x.at) === name; }).length, first ? total : null), rows);
        first = false;
      }
      rows.appendChild(row ? row(r) : rowOf(r, r.id === selected));
    });
    fill(node, out);
  }

  function sinceText() { return S.snap.version + " · 已运行 " + lasted(S.snap.uptime_s) + " · " + clock(S.snap.now) + " 更新"; }
  function drawHome() {                               // 总览里带来的那些：不用再问后端
    var B = S.boot, snap = S.snap, r = room(), g = groupOf(r) || blank(), c = g.counts, set = snap.settings, mem = r.memory;
    function n(v) { return v || 0; }

    // 波动：有什么不对劲的，放在最上面
    var notes = [], using = B.sources.filter(function (s) { return !s.resting; })[0];
    B.sources.forEach(function (s, i) {
      if (!s.resting) return;
      notes.push("天文望远镜的" + (i ? "" : "第一个") + "来源 " + s.label + " " + s.resting + "，还要歇 " + wait(s.left) + "，" +
        (using ? "现在用的是" + using.label + "。" : "现在没有可用的来源。"));
    });
    if (set.search_enabled && !B.sources.length) notes.push("天文望远镜开着，但是没有一个来源能用。去 AstrBot 里启用联网搜索的工具，或者在插件设置里换一个来源。");
    if (set.planner_mode !== "local" && !set.planner_ready) notes.push("判断模型没有就绪，她想主动开口或者续聊的时候会先旁听。");
    if (set.smart_participation && !B.chime) notes.push("没有配搭话模型，她现在不会主动开口。");
    if (r.digest_failures) notes.push("意识海连着 " + r.digest_failures + " 次没有整理成。");
    slot("home-alert").hidden = !notes.length;
    $("p", slot("home-alert")).textContent = notes.join(" ");

    slot("home-since").textContent = sinceText();
    stats(slot("home-stats"), [["听到", "Heard", n(c.observed)], ["想接话", "Considered", n(c.views)], ["起草", "Drafted", n(c.requests)], ["主动开口", "Spoke up", n(c.posted)]]);
    var t = g.tokens;
    fill(slot("home-meter"), [
      el("b", { text: "弦能" }), el("span", { text: "Token 用量" }),
      el("span.sb-meter-track", null, [el("i", { style: "--v:" + n(t.input_other) }), el("i", { style: "--v:" + n(t.input_cached) }), el("i", { style: "--v:" + n(t.output) })]),
      el("span.sb-meter-key", null, ["新输入", num(kilo(n(t.input_other)), true)]),
      el("span.sb-meter-key", null, ["缓存命中", num(kilo(n(t.input_cached)), true)]),
      el("span.sb-meter-key", null, ["输出", num(kilo(n(t.output)), true)])
    ]);

    // 这一天
    var top = Math.max.apply(null, g.hours.map(function (h) { return h.observed; }).concat([1])), peak = g.hours[0];
    g.hours.forEach(function (h) { if (h.observed > peak.observed) peak = h; });
    slot("home-peak").textContent = peak.observed ? "最热闹的一小时：" + new Date(peak.at * 1000).getHours() + " 点，" + peak.observed + " 句" : "";
    fill(slot("home-hours"), [
      el("ol", { "aria-label": "最近二十四小时，每小时听到的句数" }, g.hours.map(function (h, i) {
        var hour = new Date(h.at * 1000).getHours();
        return el("li" + (h.posted ? ".has-spoke" : "") + (i === g.hours.length - 1 ? ".is-now" : ""),
          { style: "--a:" + Math.round(h.observed / top * 1000) / 1000, title: hour + " 点：听到 " + h.observed + " 句，主动开口 " + h.posted + " 次" },
          [el("em", { text: h.posted || "" }), el("i"), el("span", { text: hour })]);
      })),
      el("div.sb-hours-key", null, [
        el("span", null, [el("i", { "data-k": "heard" }), "听到的句数"]), el("span", null, [el("i", { "data-k": "spoke" }), "她主动开口，数字是几次"]),
        el("span", null, [el("i", { "data-k": "now" }), "现在这个小时"]),
        el("span", { text: "从 " + when(snap.now - snap.uptime_s) + " 开始观测，更早的是空的" })
      ])
    ]);

    // 她现在
    fillKv(slot("home-now"), [
      { k: "察言观色", v: set.smart_participation ? "开着" : "关着", small: set.smart_participation ? "没人叫也会看情况接话" : "只在被叫到时说话" },
      { k: "判断方式", v: PLANNER[set.planner_mode] || set.planner_mode, small: set.planner_mode === "local" ? "" : set.planner_ready ? "就绪" : "没就绪", fault: set.planner_mode !== "local" && !set.planner_ready },
      { k: "续聊窗口", v: B.window.seconds + " 秒", small: "最多 " + B.window.turns + " 轮" },
      { k: "看图", v: set.caption_only ? "只用图注" : "图注加原图" },
      { k: "回答口吻", v: MODE[r.override] ? "固定用" + MODE[r.override] : "自动", small: MODE[r.override] ? "有人给这间分所指定了" : "看这一句是闲聊、问设定还是要认真答" },
      { k: "安静", v: r.quiet_left ? "还要安静 " + wait(r.quiet_left) : "没有人让她安静" }
    ]);
    bars(slot("home-modes"), [["闲聊", n(g.modes.casual)], ["卡丘", n(g.modes.lore)], ["认真", n(g.modes.assistant)]]);

    // 源能接续
    var local = set.planner_mode === "local", noChime = !B.chime && set.smart_participation, noJudge = !local && !B.planner.ready;
    fillKv(slot("home-models"), [
      { k: "对话模型", node: state(r.chat ? "on" : "wait", r.chat || "没有读到") },
      { k: "搭话模型", node: state(B.chime ? "on" : noChime ? "fault" : "wait", B.chime || "没有配"), fault: noChime },
      { k: "判断模型", node: local ? state("wait", "本地判断，不用模型") : state(noJudge ? "fault" : "on", B.planner.id || PLANNER[set.planner_mode] || "没有配"), fault: noJudge },
      { k: "识图模型", node: state(r.vision ? "on" : "wait", r.vision || "没有单独配") }
    ]);
    fillKv(slot("home-sources"), !set.search_enabled ? [{ k: "联网预查", v: "没有打开" }] : !B.sources.length ? [{ k: "来源", node: state("fault", "一个能用的都没有"), fault: true }] :
      B.sources.map(function (s) {
        return { k: s.label, node: state(s.resting ? "fault" : s === using ? "on" : "wait", s.resting ? s.resting + " · 还要歇 " + wait(s.left) : s === using ? "在用" : "备用"), fault: !!s.resting };
      }));

    // 没开口的去向
    fill(slot("home-quiet"), ["skipped", "muted", "cancelled", "repeat"].map(function (k) {
      return el("span.pg-count", null, [el("span.sb-tag", { "data-stage": k, text: STAGE[k] }), el("b", { text: comma(c[k]) })]);
    }));
    bars(slot("home-reasons"), Object.keys(g.reasons).map(function (k) { return [k, g.reasons[k]]; }).sort(function (a, b) { return b[1] - a[1]; }).slice(0, 8));

    // 下面三栏
    var s = g.search, extra = Object.keys(s).filter(function (k) { return ["attempts", "hits", "miss"].indexOf(k) < 0 && s[k]; });
    fillKv(slot("home-search"), [
      { k: "试了", v: n(s.attempts) + " 次" }, { k: "查到", v: n(s.hits) + " 次" }, { k: "没查到", v: n(s.miss) + " 次" },
      extra.length ? { k: "没查到是因为", v: extra.map(function (k) { return k + " " + s[k]; }).join("，"), long: true } : null
    ]);
    var im = g.images;
    fillKv(slot("home-images"), [
      { k: "收到", v: n(im.seen) + " 张" }, { k: "显影", v: n(im.caption) + " 张" }, { k: "没显出来", v: n(im.failed) + " 张", fault: im.failed > 0 },
      { k: "追问图里的事", v: n(im.follow) + " 次" }, { k: "定向看图", v: n(im.targeted) + " 次" }
    ]);
    fillKv(slot("home-memory"), (mem ? [
      { k: "引航者", v: comma(mem.members) + " 位", small: "有印象 " + comma(mem.profiles) },
      { k: "意识海", v: mem.digests + " 段", small: "这次观测整理了 " + n(c.digest_ok) + " 次" + (c.digest_failed ? "，" + c.digest_failed + " 次没成" : "") },
      { k: "战术短语", v: mem.glossary + " 条", small: "她在用的" }
    ] : [{ k: "群记忆", v: B.memory_on ? "还没有" : "没有打开" }]).concat([
      { k: "星图", v: comma(B.lore.chunks) + " 段", small: B.lore.titles + " 个条目" }
    ]));

    // 正在走的那一句、刚刚的几句：要开了记录才有（见 drawRecent）。没开的分所只有总览里带的环节和原因
    if (!roomId()) {
      var why = noRecords(), evs = g.events.slice(0, 8);
      fill(slot("home-route"), emptyBox(why[0], why[1] + (rooms().length ? "开了记录，这里才看得到某一句话具体走到了哪一环。" : "")));
      if (evs.length) listOf(slot("home-recent"), evs, n(c.observed), 0, eventRow);
      else fill(slot("home-recent"), emptyBox("这次观测里还没有听到什么", rooms().length && !groupOf(r) ? "插件这次启动以后，这间分所还没有人说话。" : ""));
    }
  }
  /* 一条记录现在画出来是什么样，压成一串字。两回读到的一样，就不用重摆。
     还在路上还是断在半路，要看现在几点；列表里的一行还要看有没有没保存的复盘 */
  function sigOf(d) { return JSON.stringify(d) + (nowOf(d) ? "+" : lostOf(d) ? "-" : ""); }
  function rowSig(r) { return sigOf(r) + (DRAFTS[draftKey(r.id)] ? "*" : ""); }
  // soft：自己刷新时用。和上回读到的一样就不动页面，免得鼠标正指着的东西闪一下
  function drawRecent(soft) {
    var H = S.home, routeBox = slot("home-route"), recent = slot("home-recent"), mine = latest("home");
    if (!roomId()) { H.list = H.route = ""; H.live = false; return Promise.resolve(); }
    return Promise.all([call("review", { action: "list", group: roomId(), size: 8 }), names(), drafts()]).then(function (all) {
      var res = all[0], sig;
      if (!mine()) return null;
      learn(res.items.map(function (x) { return x.nickname; }));
      if (!res.items.length) {
        H.list = H.route = ""; H.live = false;
        fill(recent, emptyBox("还没有记录"));
        fill(routeBox, emptyBox("还没有听到什么", "开了记录以后听到的第一句话，会出现在这里。"));
        return null;
      }
      sig = res.total + "|" + res.items.map(rowSig).join("|");
      if (!soft || sig !== H.list) { H.list = sig; listOf(recent, res.items, res.total, 0); }
      var pickOne = res.items.filter(nowOf)[0] || res.items.filter(function (x) { return x.reply; })[0] || res.items[0];
      return call("review", { action: "detail", group: roomId(), id: pickOne.id }).then(function (got) {
        if (!mine()) return;
        var d = got.item, dsig = sigOf(d);
        H.live = !!nowOf(d);
        if (soft && dsig === H.route) return;
        H.route = dsig;
        fill(routeBox, [
          routeOf(d, pathOf(d)),
          el("div.pg-more", null, [el("span", { text: nowOf(d) ? "这一句还在路上。" : d.reply ? "最近开口的一句。" : "最近听到的一句。" }), el("a.sb-link", { href: "#patrol/" + d.id, text: "去锚定巡查看每一环的细节" })])
        ]);
      });
    });
  }
  function renderHome() { drawHome(); return drawRecent(false); }

  /* ───────── 锚定巡查 · 记录与复盘 ───────── */

  function renderPatrol() {
    var p = S.patrol, on = !!roomId(), why;
    slot("patrol-off").hidden = on;
    slot("patrol-on").hidden = !on;
    if (!on) {
      why = noRecords();
      fill(slot("patrol-off"), emptyBox(why[0], why[1] + (S.boot.review.enabled ? "" : "打开以后，她听到的每一句话和当时的判断都会留在这里，默认留 14 天。")));
      slot("patrol-keep").textContent = "";
      stats(slot("patrol-stats"), [["记录", "Records", 0], ["她开了口", "She spoke", 0], ["已复盘", "Reviewed", 0], ["已批准", "Approved", 0]]);
      return Promise.resolve();
    }
    slot("patrol-keep").textContent = "留 " + S.boot.review.retention_days + " 天，到期自动清掉";
    tabs("patrol", p.tab);
    slot("patrol-status").value = p.status;
    slot("patrol-mode").value = p.mode;
    slot("patrol-size").value = p.size;
    slot("patrol-q").value = p.q;
    // 先要到这里的昵称和没保存的复盘（各问一次），列表一摆出来就认得人，也标得出哪几条没保存
    return Promise.all([names(), drafts()]).then(function () {
      return Promise.all([loadList(), p.tab === "compare" ? drawCompare() : null]);
    });
  }
  function tally(sum) {                               // 页首四个数，和筛选牌子上的个数
    var p = S.patrol, n = sum.counts;
    var model = slot("patrol-model"), choices = sum.models || [];
    if (p.model && p.model !== "__none" && choices.indexOf(p.model) < 0) choices = choices.concat(p.model);
    var signature = JSON.stringify(choices);
    if (model.dataset.choices !== signature) {
      var items = [el("option", { value: "", text: "全部模型" }), el("option", { value: "__none", text: "未记录" })];
      fill(model, items.concat(choices.map(function (id) { return el("option", { value: id, text: id }); })));
      model.dataset.choices = signature;
    }
    model.value = p.model;
    model.title = p.model && p.model !== "__none" ? p.model : "";
    stats(slot("patrol-stats"), [["记录", "Records", n.all], ["她开了口", "She spoke", sum.spoke], ["已复盘", "Reviewed", sum.reviewed], ["已批准", "Approved", sum.approved]]);
    chips(slot("patrol-kinds"), ["all", "chime", "direct", "followup", "near", "idle"].map(function (k) { return [k, KIND[k], n[k]]; }), p.kind, function (k) {
      p.kind = k; p.page = 1; unpin(); redraw("patrol", loadList);
    });
  }
  function putList(res, all) {                        // 左边那一列：记录和翻页。焦点原来在哪一行，摆完还在那一行
    var p = S.patrol, list = slot("patrol-list"), at = list.contains(document.activeElement) ? document.activeElement.closest(".sb-row") : null;
    p.items = res.items; p.total = res.total; p.pages = Math.max(1, Math.ceil(res.total / p.size));
    if (res.items.length) listOf(list, res.items, res.total, p.id);
    else fill(list, emptyBox(p.page > 1 ? "这一页已经没有记录了" : all ? "没有符合条件的记录" : "还没有记录"));
    var pageInput = slot("patrol-page");
    pageInput.max = p.pages;
    if (document.activeElement !== pageInput) pageInput.value = p.page;
    slot("patrol-total").textContent = "共 " + comma(p.total) + " 条";
    slot("patrol-pages").textContent = "/ " + p.pages;
    slot("patrol-prev").disabled = p.page <= 1;
    slot("patrol-next").disabled = p.page >= p.pages;
    if (at) refocus(list, '.sb-row[data-id="' + at.getAttribute("data-id") + '"] .sb-row-hit');
  }
  // 列表顶上的那张小条：有新记录了。点一下才换上来，不自己往下挤。n 是几条，-1 是数不清
  function news(n) {
    var p = S.patrol, box = slot("patrol-news");
    if (p.news === n && box.hidden === !n) return;
    p.news = n;
    box.hidden = !n;
    fill(box, n ? el("button.sb-news", { type: "button", "data-act": "news" }, [el("b", { text: n > 0 ? "有 " + n + " 条新记录" : "有新记录" }), el("small", { text: "点这里看" })]) : null);
  }
  function queryRecords(p) {
    var split = p.kind === "near" || p.kind === "idle";
    var body = { action: split ? "records" : "list", group: roomId(), page: p.page, size: p.size, q: p.q.trim(), status: p.status, kind: p.kind };
    ["model", "mode"].forEach(function (key) {
      if (p[key]) body[key] = p[key] === "__none" ? "" : p[key];
    });
    return call(split ? "panel" : "review", body);
  }
  function loadList() {
    var p = S.patrol, mine = latest("list");
    // 「没开口」的两半（想接没接、旁听）记录接口筛不出来，走面板自己的 records
    return Promise.all([
      queryRecords(p),
      call("panel", { action: "counts", group: roomId() })
    ]).then(function (both) {
      if (!mine()) return null;
      var res = both[0], sum = both[1], pages = Math.max(1, Math.ceil(res.total / p.size));
      if (p.page > pages) { p.page = pages; return loadList(); }   // 删到这一页空了：退回最后一页
      learn(res.items.map(function (r) { return r.nickname; }));
      tally(sum);
      putList(res, sum.counts.all);
      news(0);
      var want = parse().id || p.id;                   // 默认看第一条她开了口的
      var first = res.items.filter(function (r) { return r.reply; })[0] || res.items[0];
      if (p.gap != null) {                             // 刚删掉一条：看补到它那个位置上的一条
        first = res.items[Math.min(p.gap, res.items.length - 1)] || first;
        p.gap = null;
      }
      if (!want || (!parse().id && !res.items.some(function (r) { return r.id === want; }))) want = first ? first.id : 0;
      if (!want) { p.id = 0; p.sig = ""; p.live = false; latest("detail"); fill(slot("patrol-detail"), emptyBox("这里没有可以看的记录")); return null; }
      return pick(want);
    });
  }
  function unpin() {                                  // 换了筛选或者翻了页，就不再钉着地址里的那一条
    S.patrol.id = 0;
    if (parse().id) setHash("#patrol");
  }
  function pick(id) {
    var p = S.patrol, mine = latest("detail");
    p.id = id;
    $$(".sb-row", slot("patrol-list")).forEach(function (li) { li.classList.toggle("is-selected", Number(li.getAttribute("data-id")) === id); });
    return call("review", { action: "detail", group: roomId(), id: id }).then(function (res) {
      if (!mine()) return;
      drawDetail(res.item);
      SB.refresh(slot("patrol-detail"));
      reveal(slot("patrol-list"));
    }, function (e) {                                  // 这一条读不到（多半是过期清掉了）：只说在右边，左边的列表照旧
      if (!mine()) return;
      p.sig = ""; p.live = false;
      fill(slot("patrol-detail"), emptyBox("这一条读不到", e.message));
    });
  }
  function step(by) {                                  // 上一条、下一条
    var p = S.patrol, i = p.items.map(function (r) { return r.id; }).indexOf(p.id), next = p.items[i + by];
    if (i >= 0 && next) jump("#patrol/" + next.id);
  }
  /* 复盘里还没保存的改动，按「分所/记录」记在这里。换一条、换分所、点刷新都还在，回到那一条时原样放回去。
     沙盒里存不了本地，所以每改一下，停手半秒就往后端送一份（按后台账号记）：整页刷新、换一台设备打开，草稿都还在。
     后端那份没存上的时候，草稿只在这一页开着的时候管用，表单下面那句话会照实说 */
  var DRAFTS = {}, TOUCHED = {}, PUSH = {}, KEEPS = true;
  function draftKey(id) { return roomId() + "/" + id; }
  function drafts() {                                 // 这个账号在这间分所留着的草稿。这一页里动过的那几份以这一页为准
    var id = roomId();
    if (!id) return Promise.resolve();
    return once("drafts", function () {
      return call("panel", { action: "drafts", group: id }).then(function (res) {
        Object.keys(res.items).forEach(function (rec) {
          var key = id + "/" + rec;
          if (!TOUCHED[key]) DRAFTS[key] = res.items[rec];
        });
        keeps(true);
      }, function () { keeps(false); });
    });
  }
  function keeps(ok) {                                // 后端这一回有没有替我们留住。变了，就把表单下面那句话改过来
    if (KEEPS === ok) return;
    KEEPS = ok;
    if (S.patrol.retell) S.patrol.retell();
  }
  function holding() {
    return KEEPS ? "有改动，还没保存。草稿替你留着，换一条、刷新整页都还在" : "有改动，还没保存。换一条也替你留着，刷新整页就没了";
  }
  // 把一份草稿送到后端；DRAFTS 里已经没有它了，就是让后端也丢掉。同一份排着队送，送的总是最后的样子
  function push(key, now) {
    var q = PUSH[key] || (PUSH[key] = { timer: 0, busy: false, again: false });
    TOUCHED[key] = true;
    clearTimeout(q.timer);
    q.timer = setTimeout(function () { q.timer = 0; send(key); }, now ? 0 : 500);
  }
  function send(key) {
    var q = PUSH[key], cut = key.indexOf("/"), v = DRAFTS[key];
    if (q.busy) { q.again = true; return; }
    q.busy = true;
    call("panel", {
      action: "draft", group: key.slice(0, cut), id: Number(key.slice(cut + 1)),
      draft: v ? { ds: v.ds, rs: v.rs, preferred: v.preferred, note: v.note, approved: v.approved, revision: v.revision } : null
    }).then(function () { keeps(true); }, function () { if (v) keeps(false); }).then(function () {
      q.busy = false;
      if (q.again) { q.again = false; send(key); }
    });
  }
  function flush() {                                  // 页面要被收起来了：还在等的那几份现在就送
    Object.keys(PUSH).forEach(function (key) {
      if (!PUSH[key].timer) return;
      clearTimeout(PUSH[key].timer);
      PUSH[key].timer = 0;
      send(key);
    });
  }
  function swapRow(r) {                               // 左边的一行换成现在该有的样子；没变就不动
    var li = $('.sb-row[data-id="' + r.id + '"]', slot("patrol-list")), fresh, had;
    if (!li) return;
    fresh = rowOf(r, li.classList.contains("is-selected"));
    if (fresh.outerHTML === li.outerHTML) return;
    had = li.contains(document.activeElement);
    li.parentNode.replaceChild(fresh, li);
    if (had) refocus(fresh, ".sb-row-hit");
  }
  function remark(id) {                               // 左边那一行跟着标上「没保存」，或者去掉
    var r = S.patrol.items.filter(function (x) { return x.id === id; })[0];
    if (r) swapRow(r);
  }
  function score(name, legend, small, value) {
    return el("fieldset.sb-score", null, [
      el("legend", null, [legend, el("small", { text: small })]),
      el("div.sb-score-row", null, [0, 1, 2, 3, 4, 5].map(function (n) {
        return el("label" + (n ? "" : ".is-none"), null, [el("input", { type: "radio", name: name, value: n, checked: n === value }), el("span", { text: n ? n + " 分" : "没评" })]);
      }))
    ]);
  }
  function showDraft(d) {
    return d.kind === "silent" && (d.stage === "已撤销" || d.stage === "未发出");
  }
  function reviewAnswer(d, live) {
    var label = "小绘", body = d.reply;
    if (!body && showDraft(d)) {
      var trace = d.trace || {}, status = (d.decision || {})["起草状态"];
      if (d.draft) {
        label += " · " + (status || "草稿") + " · 未发送";
        body = d.draft;
      } else if (status === "未收到正文") {
        body = "起草中断时还没收到正文。";
      } else if (d.stage === "已撤销") {
        body = trace.requests || d.model ? "这次起草没有留下正文。" : "起草前已撤销，未调用起草模型。";
      }
      if (trace.requests) label += trace.requests.tokens ? " · 已报告 " + comma(trace.requests.tokens) + " 弦能" : " · 用量未返回";
    }
    if (!body) body = live ? "还没有发出，这一句还在路上。" : lostOf(d) ? "这一句没有发出来，记录断在了半路。" : "这一句她没有开口。";
    return el("div.sb-msg.is-hers" + (d.reply ? "" : ".is-none"), null, [
      el("b.sb-msg-who", { text: label }), el("p", null, say(body))
    ]);
  }
  function drawDetail(d) {
    var p = S.patrol, box = slot("patrol-detail");
    learn([d.nickname].concat(d.context.map(function (c) { return c.nickname; })));
    var i = p.items.map(function (r) { return r.id; }).indexOf(d.id), st = statusOf(d), steps = pathOf(d);
    var fig = routeOf(d, steps), flow = flowOf(steps), live = nowOf(d), spoke = !!(d.reply || d.draft);
    var replayBtn = el("button.sb-btn.is-sm", { type: "button", on: { click: function () { replay(fig, flow, replayBtn); } } }, el("span", { text: "回放" }));
    var saved = el("span.pg-saved", { role: "status", text: p.flash });
    var submit = el("button.sb-btn.is-primary", { type: "submit" }, el("span", { text: "保存反馈" }));
    var key = draftKey(d.id), kept = DRAFTS[key], told = false;
    var base = { ds: d.decision_score || 0, rs: spoke ? d.reply_score || 0 : 0, preferred: d.preferred || "", note: d.note || "", approved: !!d.approved };
    function same(v) { return Object.keys(base).every(function (k) { return v[k] === base[k]; }); }
    p.flash = "";
    p.sig = sigOf(d);
    p.live = !!live;
    p.retell = function () { if (told && DRAFTS[key]) dirty(holding()); };

    var form = el("form.sb-form", { novalidate: true }, [
      score("ds", "该不该开口", "给她的决定打分", d.decision_score),
      spoke ? score("rs", "说得怎么样", d.reply ? "给她的回答打分" : "给没发出去的草稿打分", d.reply_score) : el("p.sb-note", { text: "这一句她没有写回答，只评决定就行。" }),
      el("label.sb-label.is-wide", null, ["期望回复", el("textarea.sb-input.sb-private", { name: "preferred", rows: 2, maxlength: 2400, placeholder: "她当时该怎么说。觉得她不该开口，就填 SKIP" })]),
      el("div.pg-quick.is-wide", null, [
        d.reply ? el("button.sb-link", { type: "button", "data-fill": d.reply, text: "沿用她的原话" }) : null,
        el("button.sb-link", { type: "button", "data-fill": "SKIP", text: "填 SKIP（应该旁听）" })
      ]),
      el("label.sb-label.is-wide", null, ["备注", el("textarea.sb-input.sb-private", { name: "note", rows: 2, maxlength: 800, placeholder: "给自己或者别的管理员看的" })]),
      el("label.sb-check.is-wide", null, [el("input", { type: "checkbox", name: "approved", checked: d.approved }), el("span", { text: "批准这一条，导出时带上" })]),
      el("div.pg-form-end.is-wide", null, [
        submit, saved,
        el("button.sb-link.is-danger", { type: "button", "data-act": "delete", text: "删除这条记录" })
      ])
    ]);
    function dirty(text, fault) { saved.textContent = text; saved.classList.toggle("is-fault", !!fault); told = false; }
    function values() {
      var f = form.elements;
      return { ds: Number(f.ds.value) || 0, rs: f.rs ? Number(f.rs.value) || 0 : 0, preferred: f.preferred.value, note: f.note.value, approved: f.approved.checked };
    }
    function put(v) {
      var f = form.elements;
      f.ds.value = String(v.ds);
      if (f.rs) f.rs.value = String(v.rs);
      f.preferred.value = v.preferred;
      f.note.value = v.note;
      f.approved.checked = v.approved;
    }
    function hold() {                                  // 每改一下都记一份；改回原样就不算没保存
      var v = values(), had = !!DRAFTS[key], back = same(v);
      if (back) { delete DRAFTS[key]; dirty(""); }
      else { v.revision = d.revision; DRAFTS[key] = v; dirty(holding()); told = true; }
      push(key);
      if (had === back) remark(d.id);
    }
    put(base);
    if (kept && same(kept)) {                          // 留着的草稿和已经保存的一模一样（多半是保存以后，后端那份没来得及丢）：用不着了
      delete DRAFTS[key];
      push(key, true);
      remark(d.id);
      kept = null;
    }
    if (kept) {                                        // 上次没保存就走开了：原样放回去
      put(kept);
      if (kept.revision === d.revision) dirty("这是你上次没保存的改动");
      else dirty("这一条后来在别处保存过。下面还是你上次没保存的改动，保存会盖掉那边的", true);
    }
    form.addEventListener("click", function (ev) {
      var b = ev.target.closest ? ev.target.closest("button") : null;
      if (!b) return;
      if (b.hasAttribute("data-fill")) { form.elements.preferred.value = b.getAttribute("data-fill"); hold(); }
      if (b.getAttribute("data-act") === "delete") remove(d);
    });
    form.addEventListener("input", hold);
    form.addEventListener("change", hold);
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (submit.disabled) return;
      var at = form.contains(document.activeElement) ? document.activeElement : null;   // 保存后整块重画，记住焦点原来在哪
      var back = !at ? "" : at.name ? '[name="' + at.name + '"]' + (at.type === "radio" ? ":checked" : "") : 'button[type="submit"]';
      submit.disabled = true;                          // 连点两下会撞上「记录已有变化」
      dirty("正在保存");
      call("review", {
        action: "save", group: roomId(), id: d.id, revision: d.revision,
        decision_score: Number(form.elements.ds.value), reply_score: form.elements.rs ? Number(form.elements.rs.value) : 0,
        preferred: form.elements.preferred.value.trim(), note: form.elements.note.value.trim(), approved: form.elements.approved.checked
      }).then(function () {
        delete DRAFTS[key];
        push(key, true);
        p.flash = "已保存";
        return redraw("patrol", loadList).then(function () {
          if (back) refocus(slot("patrol-detail"), "form.sb-form " + back);
        });
      }, function (e) {
        submit.disabled = false;
        dirty(e.message, true);
      });
    });

    fill(box, [
      el("div.sb-crumb", null, [
        el("b", { text: i >= 0 ? "第 " + comma((p.page - 1) * p.size + i + 1) + " 条" : "单独打开的一条" }),
        el("span", { text: i >= 0 ? "共 " + comma(p.total) + " 条" : "不在左边这一页里" }),
        el("time", { text: monthDay(d.at) + " " + clock(d.at, true) }),
        state(STATUS[st][0], STATUS[st][1]),
        el("div.sb-crumb-end", null, el("div.sb-pager", null, [
          el("button", { type: "button", "aria-label": "上一条", disabled: i <= 0, on: { click: function () { step(-1); } } }, "‹"),
          el("button", { type: "button", "aria-label": "下一条", disabled: i < 0 || i >= p.items.length - 1, on: { click: function () { step(1); } } }, "›")
        ]))
      ]),
      sec("这一句", "Message", null, el("div.sb-talk", null, [
        el("div.sb-msg", null, [
          el("b.sb-msg-who.sb-name", { text: d.nickname }),
          d.quote ? el("span.sb-msg-quote", null, say(d.quote)) : null,
          el("p", null, say(d.text)),
          d.caption ? el("span.sb-msg-seen", null, ["影像所见：", say(d.caption)]) : null
        ]),
        reviewAnswer(d, live)
      ])),
      sec("弦能回路", "Route", el("span.pg-inline", null, [el("span", { text: "一句话的去向" }), steps.length > 2 ? replayBtn : null]), [fig, flow]),
      sec("前后消息", "Around it", "往前最多六句，往后最多四句", el("ol.sb-thread", null, d.context.map(function (c) {
        return [
          el("li" + (c.focus ? ".is-focus" : ""), null, [el("time", { text: clock(c.at) }), el("b.sb-name", { text: c.nickname }), el("p", null, say(c.text))]),
          c.reply ? el("li.is-hers", null, [el("time"), el("b", { text: "小绘" }), el("p", null, say(c.reply))]) : null
        ];
      }))),
      sec("复盘", "Review", "分数和期望回复只留在这里，不会发到群里", form)
    ]);
  }
  function remove(d) {
    ask({ title: "删除这条记录？", text: "删除后不能恢复。如果它已经批准，导出里也不会再有这一条。", yes: "删除" }).then(function (yes) {
      if (!yes) return;
      call("review", { action: "delete", group: roomId(), id: d.id, revision: d.revision }).then(function () {
        var p = S.patrol, i = p.items.map(function (r) { return r.id; }).indexOf(d.id);
        delete DRAFTS[draftKey(d.id)];
        push(draftKey(d.id), true);
        p.gap = i < 0 ? null : i;
        p.id = 0;
        if (parse().id) setHash("#patrol");
        redraw("patrol", loadList).then(function () {
          refocus(slot("patrol-list"), ".is-selected .sb-row-hit");   // 原来按的那个按钮没了，焦点放到接手的那一行
        });
      }, function (e) { sorry("没有删掉", e); });
    });
  }
  // 沙盒里剪贴板接口用不了，退回老办法：选中文本框，让浏览器复制
  function copyFrom(area, note) {
    function told(ok) { note.textContent = ok ? "已复制" : "这里复制不了，请在框里全选以后自己复制"; }
    function old() { area.focus(); area.select(); try { return document.execCommand("copy"); } catch (e) { return false; } }
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(area.value).then(function () { told(true); }, function () { told(old()); });
    else told(old());
  }
  function download(name, text) {
    var url = URL.createObjectURL(new Blob([text], { type: "application/x-ndjson" })), a = el("a", { href: url, download: name, hidden: true });
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
  }
  function exportAll() {
    call("review", { action: "export", group: roomId() }).then(function (res) {
      if (!res.count) {
        ask({ title: "还没有可以导出的记录", text: "在复盘里填好期望回复、勾上「批准这一条」，这里才有东西。", no: "关上" });
        return;
      }
      var text = el("textarea.sb-input.pg-export", { readonly: true, "aria-label": "导出的内容" }), note = el("span.pg-saved", { role: "status" });
      var day = new Date(S.snap.now * 1000), file = "starboard-" + day.getFullYear() + pad(day.getMonth() + 1) + pad(day.getDate()) + ".jsonl";
      text.value = res.jsonl;
      ask({ title: "导出已批准的记录", text: "一共 " + res.count + " 条，一行一条，JSONL 格式。说话人的昵称和 @ 已经换成「群友」，别的群友的名字、你手写的期望回复里提到的名字不会自动换掉，发给别人之前再看一遍。", wide: true, no: "关上", body: [text, el("div.pg-form-end", null, [
        el("button.sb-btn.is-sm", { type: "button", on: { click: function () { copyFrom(text, note); } } }, el("span", { text: "复制" })),
        el("button.sb-btn.is-sm", { type: "button", on: { click: function () { download(file, text.value); note.textContent = "已经交给浏览器保存：" + file; } } }, el("span", { text: "存成文件" })),
        note
      ])] });
      text.setSelectionRange(0, 0);                    // 打开时光标会落在文本末尾，把它拉回开头
      text.scrollTop = text.scrollLeft = 0;
    }, function (e) { sorry("没有导出来", e); });
  }
  function drawCompare(soft) {
    var mine = latest("compare");
    return call("panel", { action: "summary", group: roomId() }).then(function (res) {   // 面板这份把「没开口」拆成想接没接、旁听
      var sig = JSON.stringify(res.items);
      if (!mine() || (soft === true && sig === S.patrol.cmp)) return;
      S.patrol.cmp = sig;
      function mark(avg, n) { return n ? Number(avg).toFixed(1) + "（" + n + " 条）" : "还没评"; }
      if (!res.items.length) {
        fill(slot("patrol-compare"), el("caption", null, emptyBox("还没有复盘过的记录", "在「逐条记录」里给几条打了分，这里就能按类型、模型、提示词版本来比。")));
        return;
      }
      fill(slot("patrol-compare"), [
        el("thead", null, el("tr", null, ["类型", "回复模型", "提示词版本"].map(function (h) { return el("th", { text: h }); })
          .concat(["复盘过", "该不该开口", "说得怎么样", "已批准"].map(function (h) { return el("th.is-num", { text: h }); })))),
        el("tbody", null, res.items.map(function (r) {
          return el("tr", null, [el("td", { text: KIND[r.kind] || r.kind }), el("td", { text: r.model || "没有用模型" }), el("td", { text: r.variant || "—" }),
            el("td.is-num", { text: comma(r.n) }), el("td.is-num", { text: mark(r.decision, r.dn) }), el("td.is-num", { text: r.kind === "idle" && !r.rn ? "不适用" : mark(r.response, r.rn) }), el("td.is-num", { text: comma(r.approved) })]);
        }))
      ]);
    });
  }

  /* ───────── 记忆芯片 · 群友印象 ───────── */

  // 印象、摘要、黑话都是从聊天里整理出来的，后端让它们和记录走同一道门。看不了的时候：[一句话, 多解释一句]
  function memoryShut() {
    if (!rooms().length) return noRecords();
    if (!S.boot.memory_on) return ["群记忆没有打开", "在插件设置里打开 enable_group_memory 以后，她才会记下对群友的印象、整理话题摘要。"];
    if (roomId()) return null;
    return ["这间分所的印象现在看不了", "印象、摘要和黑话都是从聊天里整理出来的，只对开了记录的分所、能看记录的账号开放。" + noRecords()[1] + "上面四个数不受影响。"];
  }
  // 印象是整理话题摘要的时候才改的。这几个数没变，这一页就没有新东西
  function chipsSig() { var m = room().memory || {}; return [roomId(), S.boot.memory_on, m.members, m.profiles, m.digests, m.glossary].join("|"); }
  function renderChips() {
    var c = S.chips, mem = room().memory || {}, shut = memoryShut(), mine = latest("chips");
    c.sig = chipsSig();
    stats(slot("chips-stats"), [["引航者", "Members", mem.members], ["有印象", "Remembered", mem.profiles], ["意识海", "Digests", mem.digests], ["战术短语", "Phrases", mem.glossary]]);
    slot("chips-shut").hidden = !shut;
    slot("chips-on").hidden = !!shut;
    if (shut) { fill(slot("chips-shut"), emptyBox(shut[0], shut[1])); return Promise.resolve(); }
    tabs("chips", c.tab);
    slot("chips-q").value = c.q;
    slot("chips-sort").value = c.sort;
    if (c.tab === "digests") return drawDigests();
    if (c.tab === "glossary") return drawGlossary();
    return Promise.all([call("memory", { action: "members", group: roomId(), q: c.q.trim(), sort: c.sort, page: c.page, size: MEMBERS }), names(), drafts()]).then(function (all) {
      var res = all[0];
      if (!mine()) return null;
      var pages = Math.max(1, Math.ceil(res.total / MEMBERS));
      if (c.page > pages) { c.page = pages; return renderChips(); }
      learn(res.items.map(function (m) { return m.nickname; }));
      if (!res.items.some(function (m) { return m.id === c.who; })) c.who = res.items[0] ? res.items[0].id : "";
      slot("chips-none").hidden = slot("chips-tools").hidden = slot("chips-split").hidden = false;
      if (!res.known) {                                // 一个人都不认识：不摆左右两栏，整块说明
        slot("chips-tools").hidden = slot("chips-split").hidden = true;
        fill(slot("chips-none"), emptyBox("这间分所她还不认识谁", "群里聊上一阵子，她会自己记下对每个人的印象。"));
        return null;
      }
      slot("chips-none").hidden = true;
      if (!res.items.length) {
        fill(slot("chips-list"), emptyBox("没有找到这位引航者"));
      } else {
        var had = slot("chips-list").contains(document.activeElement);
        fill(slot("chips-list"), res.items.map(function (m) {
          var on = m.id === c.who;
          return el("button.sb-mini" + (on ? ".is-selected" : ""), { type: "button", "aria-pressed": String(on), on: { click: function () { c.who = m.id; redraw("chips"); } } }, [
            el("span.sb-mini-face", { "aria-hidden": "true", text: first(m.nickname) }),
            el("b.sb-name", { text: m.nickname }),
            el("span.sb-mini-sub", { text: "发言 " + comma(m.msg_count) + " · " + (dayName(m.updated_at).length === 2 ? dayName(m.updated_at) : monthDay(m.updated_at)) }),
            el("span.sb-mini-note", null, m.notes ? say(m.notes) : "还没有印象")
          ]);
        }));
        if (had) refocus(slot("chips-list"), ".is-selected");
      }
      pager(slot("chips-pager"), "一页 " + MEMBERS + " 位", c.page, pages, function (to) { c.page = to; redraw("chips"); });
      var me = res.items.filter(function (m) { return m.id === c.who; })[0];
      if (!me) { latest("member"); fill(slot("chips-detail"), emptyBox("左边点一位引航者，这里看她对这个人的印象")); return null; }
      return drawMember(me, res.known);
    });
  }
  function drawMember(m, total) {
    var facts = m.facts, rank = m.rank, mine = latest("member");
    function of() { var kinds = arguments; return facts.filter(function (f) { return Array.prototype.indexOf.call(kinds, f.kind) >= 0; }); }
    function field(kind, name, en, list, none) {
      return el("div.sb-field", { "data-kind": kind }, [el("dt", null, [el("span", { text: name }), el("i.sb-en", { text: en })]),
        el("dd", null, list.length ? list.map(function (t) { return el("p", null, say(t)); }) : el("p", { text: none }))]);
    }
    var trend = of("trend")[0];
    var chip = el("article.sb-chip", null, [
      el("header.sb-chip-head", null, [el("h3", null, who(m.nickname)), el("span.sb-chip-role", { text: "发言第 " + rank })]),
      el("div.sb-chip-card", null, [
        el("span.sb-chip-id", { text: "CHIP · K-" + pad(rank) }),
        el("b.sb-chip-name.sb-name", { "aria-hidden": "true", text: m.nickname }),
        el("span.sb-chip-face", { "aria-hidden": "true", text: first(m.nickname) }),
        el("span.sb-chip-status", null, trend ? say(trend.note) : "还没有近况"),
        el("span.sb-chip-count", null, [el("i", { text: "发言" }), num(m.msg_count, true)]),
        el("span.sb-chip-date", { text: monthDay(m.updated_at) })
      ]),
      el("dl.sb-fields", null, [
        field("log", "观测记录", "Observation log", of("base", "fact").map(function (f) { return f.note; }), "还没记下什么。"),
        field("quote", "个性语录", "Personal quote", of("joke").map(function (f) { return f.note; }), "还没有群梗。"),
        field("life", "生活", "Lifestyle", of("preference").map(function (f) { return "偏好：" + f.note; }).concat(of("trend").map(function (f) { return "近况：" + f.note; })), "还不知道。"),
        field("archive", "综合档案", "Data archive", ["发言 " + comma(m.msg_count) + " · 记了 " + facts.length + " 条 · " + monthDay(m.updated_at) + " 更新"], "")
      ])
    ]);
    var table = facts.length ? el("div.pg-scroll", null, el("table.sb-table", null, [
      el("thead", null, el("tr", null, [el("th", { text: "印象" }), el("th", { text: "类别" }), el("th.is-num", { text: "印证" }), el("th.is-num", { text: "还记多久" }), el("th", null, el("span.sb-vh", { text: "操作" }))])),
      el("tbody", null, facts.map(function (f, at) {
        var kept = f.kind === "base";                  // 长期印象不过期，也不数印证了几次
        return el("tr", null, [el("td.pg-wrap", null, say(f.note)), el("td.pg-nowrap", { text: FACT[f.kind] || f.kind }), el("td.is-num", { text: kept ? "—" : f.hits + " 次" }), el("td.is-num", { text: kept ? "一直记着" : leftOf(f.expires_at) }),
          el("td.is-num", null, el("button.sb-link.is-danger", { type: "button", text: "忘掉", on: { click: function () { forget(m, f, at); } } }))]);
      }))
    ])) : emptyBox("还没有这位引航者的印象", "发言还不够多，或者说的都是不用记的话。");
    var recent = el("div.sb-list");
    var head = el("section.sb-sec", { style: "--sb-wobble:1" }, [
      el("div.sb-sec-head", null, [el("h2", { text: "记忆芯片" }), el("i.sb-en", { text: "Memory chip" }), el("span.sb-sec-rule"), el("span.sb-sec-aside", { text: "发言第 " + rank + " · 共 " + comma(total) + " 位" })]),
      chip
    ]);
    fill(slot("chips-detail"), [
      head,
      sec("每一条印象", "Notes", "印证得越多，记得越久", table),
      sec("最近和这位有关的几句", "Recent", null, recent)
    ]);
    return call("review", { action: "list", group: roomId(), q: m.nickname, size: 3 }).then(function (res) {
      if (!mine()) return;
      if (res.items.length) listOf(recent, res.items, null, 0);
      else fill(recent, emptyBox("记录里还没有这位的话"));
    }, function (e) { if (mine()) fill(recent, emptyBox("这几句没有读到", e.message)); });
  }
  function forget(m, f, at) {                         // at：这一条在表里排第几
    ask({ title: "让她忘掉这一条？", text: ["「", say(f.note), "」忘掉以后，她回答时不会再用到。群里以后再提起，她可能重新记下。"], yes: "忘掉" }).then(function (yes) {
      if (!yes) return;
      call("memory", { action: "forget", group: roomId(), member: m.id, fact: f.id }).then(function () {
        redraw("chips").then(function () {             // 按过的那个按钮没了：焦点给补到这个位置上的一条，一条不剩就回到左边这位
          var left = $$("tbody button", slot("chips-detail"));
          if (left.length) left[Math.min(at, left.length - 1)].focus(); else refocus(slot("chips-list"), ".is-selected");
        });
      }, function (e) {
        sorry("没有忘掉", e).then(function () { redraw("chips"); });
      });
    });
  }
  function drawDigests() {
    var c = S.chips, mine = latest("digests");
    return call("memory", { action: "digests", group: roomId(), page: c.dpage, size: 5 }).then(function (res) {
      if (!mine()) return null;
      var pages = Math.max(1, Math.ceil(res.total / 5)), box = slot("chips-digests");
      if (c.dpage > pages) { c.dpage = pages; return drawDigests(); }
      box.hidden = !res.items.length;
      fill(box, res.items.map(function (d, i) {
        var newest = c.dpage === 1 && !i;
        return el("li" + (newest ? ".is-now" : ""), null, [
          el("div.sb-flow-head", null, [el("b", { text: when(d.created_at) }), el("span.sb-flow-sum", { text: newest ? "最新的一段，她现在拿它当背景" : "" }), el("span.sb-flow-meta", { text: "整理了 " + d.msg_count + " 句" })]),
          el("div.sb-flow-body", null, el("p", null, say(d.digest_text)))
        ]);
      }));
      var row = el("div.sb-pager-row");
      if (res.total) pager(row, "一页 5 段，新的在前", c.dpage, pages, function (to) { c.dpage = to; redraw("chips", drawDigests); });
      fill(slot("chips-digests-pager"), res.total ? row : emptyBox("意识海还是空的", "群里攒够一批消息，她才会整理第一段。"));
      return null;
    });
  }
  function drawGlossary() {
    var mine = latest("glossary");
    return call("memory", { action: "glossary", group: roomId(), size: 100 }).then(function (res) {
      if (!mine()) return;
      var box = slot("chips-glossary");
      if (!res.items.length) { fill(box, el("caption", null, emptyBox("还没有记下这个群自己的说法"))); return; }
      fill(box, [
        res.total > res.items.length ? el("caption", { text: "一共 " + res.total + " 条，这里是印证最多的 " + res.items.length + " 条" }) : null,
        el("thead", null, el("tr", null, [el("th", { text: "战术短语" }), el("th", { text: "意思" }), el("th", { text: "她用不用" }), el("th.is-num", { text: "印证" }), el("th.is-num", { text: "还记多久" })])),
        el("tbody", null, res.items.map(function (g) {
          return el("tr", null, [el("td", null, say(g.term)), el("td.pg-wrap", null, say(g.meaning)), el("td", null, state(g.used ? "on" : "wait", g.used ? "在用" : "再听到一次才用")),
            el("td.is-num", { text: g.hits + " 次" }), el("td.is-num", { text: leftOf(g.expires_at) })]);
        }))
      ]);
    });
  }

  /* ───────── 星图 · 卡丘设定库 ───────── */

  var NOTES = "星绘诊疗笔记(主观记忆)";
  function catName(c) { return c === NOTES ? "星绘笔记" : c; }
  function shortTitle(title, main) {                  // 星图上的名字要短
    var t = title.replace(/^剧情故事\//, ""), m = /《[^》]+》/.exec(t);
    if (m) return m[0];
    return main && t.indexOf(main + "/") === 0 ? t.slice(main.length + 1) : t;
  }
  function gist(text) { return String(text || "").replace(/\s+/g, " ").slice(0, 80); }   // 一段正文的开头，放在折起来的那一行里
  var RANK = { 0: "星绘笔记，最先翻", 1: "优先", 2: "普通" };
  // 一段设定：折起来看开头，点开看原文
  function chunkOf(c, title, open, now) {
    var head = [el("b", { text: title }), el("span.sb-flow-sum", { text: gist(c.text) }), el("span.sb-flow-meta", { text: "#" + c.id + " · " + c.chars + " 字" })];
    return el("li" + (now ? ".is-now" : ""), null, el("details", { open: open }, [el("summary.sb-flow-head", null, head), el("div.sb-flow-body", null, [
      el("p.pg-text", { text: c.text }),
      c.priority == null ? null : kv([{ k: "片段编号", v: "#" + c.id }, { k: "翻的先后", v: RANK[c.priority] || String(c.priority) }, { k: "长度", v: c.chars + " 字" }])
    ])]));
  }
  function overview() {                               // 设定库随插件带着，不会变，读一次就够
    var a = S.atlas;
    if (!a.view) a.view = call("lore", { action: "overview" }).catch(function (e) { a.view = null; throw e; });
    return a.view;
  }

  function renderAtlas() {
    var a = S.atlas, mine = latest("atlas");
    tabs("atlas", a.tab);
    slot("atlas-q").value = a.q;
    slot("atlas-alias-q").value = a.aq;
    return overview().then(function (res) {
      if (!mine()) return null;
      var s = res.stats;
      stats(slot("atlas-stats"), [["片段", "Chunks", s.chunks], ["条目", "Entries", s.titles], ["别名", "Aliases", s.aliases], ["星绘笔记", "Her notes", s.notes]]);
      if (a.tab === "aliases") return drawAliases();
      if (a.tab === "probe") return drawProbe();
      chips(slot("atlas-cats"), [["", "全部", s.titles]].concat(res.categories.map(function (c) { return [c.name, catName(c.name), c.titles, c.name + "：" + c.chunks + " 段"]; })), a.cat, function (c) {
        a.cat = c; a.page = 1; redraw("atlas");
      });
      return Promise.all([
        call("lore", { action: "entries", category: a.cat, q: a.q.trim(), page: a.page, size: LORE_SIZE }),
        call("lore", { action: "entry", title: a.title, category: a.tcat }).catch(function (e) { return { error: e.message }; })   // 条目读不到只说在右边
      ]).then(function (both) {
        if (!mine()) return null;
        var list = both[0], entry = both[1], pages = Math.max(1, Math.ceil(list.total / LORE_SIZE));
        if (a.page > pages) { a.page = pages; return renderAtlas(); }
        if (!entry.error) a.tcat = entry.category;
        var box = slot("atlas-list"), had = box.contains(document.activeElement);
        if (!list.items.length) fill(box, !a.q.trim() ? emptyBox("这里没有条目") :
          emptyBox("没有叫这个名字的条目", a.cat ? "只找了「" + catName(a.cat) + "」这一类。点上面的「全部」，在整个设定库里找。" : ""));
        else {
          fill(box, [
            el("div.sb-group", null, [el("b", { text: a.cat ? catName(a.cat) : "全部" }), el("i.sb-en", { text: a.q.trim() ? "Search" : "By size" }), el("span.sb-group-fill"),
              el("span.sb-count", null, [num(list.items.length), num("/" + comma(list.total), true)])]),
            el("ul.sb-rows", null, list.items.map(function (e) {
              var on = e.title === a.title && e.category === a.tcat;
              return el("li.sb-row" + (on ? ".is-selected" : ""), null, [
                el("span.sb-tag", { text: catName(e.category) }), el("span.sb-row-text", { text: e.title, title: e.title }), el("time", { text: e.chunks + " 段" }), el("i.sb-row-mark", { "aria-hidden": "true" }),
                el("button.sb-row-hit", { type: "button", "aria-label": "看条目：" + e.title, on: { click: function () { openEntry(e.title, e.category); } } })
              ]);
            }))
          ]);
        }
        pager(slot("atlas-pager"), "按段数从多到少", a.page, pages, function (to) { a.page = to; redraw("atlas"); });
        if (had) refocus(box, ".is-selected .sb-row-hit");
        drawEntry(entry);
        SB.refresh(pageOf("atlas"));
        reveal(box);
        return null;
      });
    });
  }
  function openEntry(title, category, jump) {         // jump：从星图、别名表点过来的，把左边的分类也换过去
    var a = S.atlas;
    a.title = title; a.tcat = category;
    a.tab = "entries";
    if (!jump) { redraw("atlas"); return; }
    redraw("atlas", function () {
      return call("lore", { action: "entry", title: title, category: category }).then(function (e) {
        a.cat = e.category; a.tcat = e.category; a.page = 1; a.q = "";
      }, function () {}).then(renderAtlas).then(function () {
        refocus(slot("atlas-detail"), ".pg-title h3");   // 点过的那颗星已经重画了，焦点落到新条目的名字上
      });
    });
  }
  function drawEntry(e) {
    var box = slot("atlas-detail");
    if (e.error) { fill(box, emptyBox("这个条目读不到", e.error)); return; }
    var map = el("div.sb-map", null, [
      el("button.sb-map-node.is-main", { type: "button", disabled: true }, el("span", { text: shortTitle(e.title) }))
    ].concat(e.related.map(function (r) {
      return el("button.sb-map-node", { type: "button", "data-kin": r.kin, title: r.title + "（" + catName(r.category) + "，" + r.chunks + " 段）", on: { click: function () { openEntry(r.title, r.category, true); } } },
        [el("span", { text: shortTitle(r.title, r.kin === "主条目" ? "" : e.title) }), el("small", { text: r.kin })]);
    })));
    var kins = [];
    e.related.forEach(function (r) { if (kins.indexOf(r.kin) < 0) kins.push(r.kin); });
    fill(box, [
      el("div.pg-title", null, [el("h3", { tabindex: "-1", text: e.title }), el("span", { text: catName(e.category) }), el("span", { text: e.total + " 段" })]),
      e.aliases.length ? el("p.pg-also", null, ["群友这么叫也认得出：", e.aliases.map(function (x, i) { return [i ? "、" : "", el("b", { text: x.alias }), x.strong ? "" : "（弱）"]; })]) : null,
      sec("连着的条目", "Linked entries", e.related.length ? "点一颗星，去看那一条" : null, e.related.length ? [
        map,
        el("p.sb-map-key", null, [el("span", { text: "一支连线是一种来由：" + kins.join("、") + "。" }), el("span", { text: "库里没有现成的关联，这是照条目名和别名推出来的。" })])
      ] : emptyBox("没有连到别的条目", "连线是照条目名和别名推的，这一条的名字没有和别的对上。")),
      sec("片段", "Chunks", "她回答时翻的就是这些", el("ol.sb-flow", null, e.chunks.map(function (c) { return chunkOf(c, c.section || "概览"); })))
    ]);
  }
  function drawAliases() {
    var a = S.atlas, mine = latest("aliases");
    return call("lore", { action: "aliases", q: a.aq.trim(), page: a.apage, size: 50 }).then(function (res) {
      if (!mine()) return null;
      var pages = Math.max(1, Math.ceil(res.total / 50));
      if (a.apage > pages) { a.apage = pages; return drawAliases(); }
      fill(slot("atlas-aliases"), res.items.length ? [
        el("thead", null, el("tr", null, [el("th", { text: "别名" }), el("th", { text: "指向的条目" }), el("th", { text: "强弱" })])),
        el("tbody", null, res.items.map(function (x) {
          return el("tr", null, [el("td", { text: x.alias }), el("td", null, el("button.sb-link", { type: "button", text: x.target, on: { click: function () { openEntry(x.target, "", true); } } })),
            el("td", null, state(x.strong ? "on" : "wait", x.strong ? "强，出现就算认出" : "弱，还要看上下文"))]);
        }))
      ] : el("caption", null, emptyBox("没有这个别名")));
      pager(slot("atlas-aliases-pager"), "共 " + res.total + " 个别名", a.apage, pages, function (to) { a.apage = to; redraw("atlas", drawAliases); });
      return null;
    });
  }
  function drawProbe() {
    var a = S.atlas, form = slot("atlas-probe"), out = slot("atlas-probe-out"), mine = latest("probe");
    form.elements.q.value = a.probe;
    if (!a.probe.trim()) { fill(out, emptyBox("写一句群里会出现的话，再点「试一下」")); return Promise.resolve(); }
    return call("lore", { action: "probe", q: a.probe.trim() }).then(function (res) {
      if (!mine()) return;
      function list(hits, lead) {
        return el("ol.sb-flow", null, hits.map(function (h, i) { return chunkOf(h, h.title + " · " + (h.section || "概览"), lead && !i, lead && !i); }));
      }
      fill(out, [
        sec("认出的名字", "Names found", "靠条目名和别名表", res.names.length ? kv(res.names.map(function (n) {
          return { k: n.alias ? "「" + n.alias + "」" : "条目名", node: [el("button.sb-link", { type: "button", text: n.target, on: { click: function () { openEntry(n.target, "", true); } } }), n.alias ? el("small", { text: n.strong ? "强别名" : "弱别名" }) : null] };
        })) : emptyBox("没有认出条目名", "回答之前就不会先带上设定。")),
        sec("会带给她的片段", "Chunks she would get", !res.ahead ? null : res.hits.length ? "回答之前先放进提示词里，共 " + res.hits.length + " 段（最多 " + res.limit.top + " 段、" + comma(res.limit.chars) + " 字）" : null,
          !res.ahead ? emptyBox("预先带设定这一项关着", "她不会提前带上设定，觉得需要的时候自己去翻。") : res.hits.length ? list(res.hits, true) : emptyBox("这一句不会预先带上设定")),
        sec("她自己去翻会翻到", "If she looks it up", "拿这句原话去搜全文。真到那时候，查什么词由她自己定", res.search.length ? list(res.search) : emptyBox("按这句话的字面，库里没有搜到别的"))
      ]);
    });
  }

  /* ───────── 事件 ───────── */

  function typed(name, apply) {                       // 搜索框：停手 200 毫秒再查
    var timer = 0;
    slot(name).addEventListener("input", function () {
      var v = this.value;
      clearTimeout(timer);
      timer = setTimeout(function () {
        if (slot(name).value === v) apply(v);
      }, 200);
    });
  }

  roomBtn.addEventListener("click", function () { if (menu.hidden) openMenu(); else closeMenu(); });
  menu.addEventListener("click", function (ev) {
    var b = ev.target.closest ? ev.target.closest("button[data-room]") : null;
    if (!b) return;
    closeMenu(true);
    setRoom(Number(b.getAttribute("data-room")));
  });
  menu.addEventListener("keydown", function (ev) {
    var all = $$("button", menu), i = all.indexOf(document.activeElement);
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault(); all[(i + (ev.key === "ArrowDown" ? 1 : -1) + all.length) % all.length].focus(); }
  });
  document.addEventListener("click", function (ev) { if (!menu.hidden && !menu.contains(ev.target) && !roomBtn.contains(ev.target)) closeMenu(); });
  window.addEventListener("resize", function () { closeMenu(); });
  window.addEventListener("scroll", function () { closeMenu(); }, true);

  document.getElementById("mask").addEventListener("change", function () { app.classList.toggle("is-masked", this.checked); });
  reloadBtn.addEventListener("click", function () { boot(true); });

  app.addEventListener("click", function (ev) {
    var b = ev.target.closest ? ev.target.closest("[data-tabs] button, [data-act]") : null;
    if (!b) return;
    if (b.getAttribute("data-act") === "export") { exportAll(); return; }
    if (b.getAttribute("data-act") === "boot") { boot(); return; }
    if (b.getAttribute("data-act") === "news") {     // 把新记录换上来：回到第一页，筛选不动
      S.patrol.page = 1;
      redraw("patrol", loadList).then(function () { refocus(slot("patrol-list"), ".sb-row-hit"); });
      return;
    }
    var name = b.parentElement.getAttribute("data-tabs");
    if (!name) return;
    S[name].tab = b.getAttribute("data-tab");
    redraw(name);
  });
  function patrolPage(value) {
    var p = S.patrol, page = Math.trunc(Number(value));
    p.page = value && Number.isFinite(page) ? Math.max(1, page) : p.page;
    slot("patrol-page").value = p.page;
    unpin();
    redraw("patrol", loadList);
  }
  slot("patrol-page").addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") {
      ev.preventDefault();
      ev.stopPropagation();
      patrolPage(this.value && Math.min(S.patrol.pages, Number(this.value)));
    }
    if (ev.key === "Escape") this.value = S.patrol.page;
  });
  slot("patrol-prev").addEventListener("click", function () { patrolPage(S.patrol.page - 1); });
  slot("patrol-next").addEventListener("click", function () { patrolPage(S.patrol.page + 1); });
  slot("patrol-go").addEventListener("click", function () { patrolPage(Math.min(S.patrol.pages, Number(slot("patrol-page").value))); });
  ["mode", "model", "size"].forEach(function (key) {
    slot("patrol-" + key).addEventListener("change", function () {
      var p = S.patrol, first = (p.page - 1) * p.size;
      p[key] = key === "size" ? Number(this.value) : this.value;
      patrolPage(key === "size" ? Math.floor(first / p.size) + 1 : 1);
    });
  });
  slot("patrol-reset").addEventListener("click", function () {
    Object.assign(S.patrol, { page: 1, model: "", mode: "", status: "all", kind: "all", q: "" });
    unpin();
    redraw("patrol");
  });
  slot("patrol-status").addEventListener("change", function () { S.patrol.status = this.value; S.patrol.page = 1; unpin(); redraw("patrol"); });
  typed("patrol-q", function (v) { S.patrol.q = v; S.patrol.page = 1; unpin(); redraw("patrol", loadList); });
  slot("chips-sort").addEventListener("change", function () { S.chips.sort = this.value; S.chips.page = 1; redraw("chips"); });
  typed("chips-q", function (v) { S.chips.q = v; S.chips.page = 1; redraw("chips"); });
  typed("atlas-q", function (v) { S.atlas.q = v; S.atlas.page = 1; redraw("atlas"); });
  typed("atlas-alias-q", function (v) { S.atlas.aq = v; S.atlas.apage = 1; redraw("atlas", drawAliases); });
  slot("atlas-probe").addEventListener("submit", function (ev) {
    ev.preventDefault();
    S.atlas.probe = this.elements.q.value;
    redraw("atlas", drawProbe);
  });

  document.addEventListener("keydown", function (ev) {
    lastKey = Date.now();
    if (ev.key === "Escape") closeMenu(true);
    if (S.page !== "patrol" || dlg.open) return;
    var typing = /^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName || "");
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter") {
      var form = $("form.sb-form", slot("patrol-detail"));
      if (form) { ev.preventDefault(); form.requestSubmit ? form.requestSubmit() : form.dispatchEvent(new Event("submit", { cancelable: true })); }
      return;
    }
    if (typing || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    if (ev.key === "j" || ev.key === "J") step(1);
    if (ev.key === "k" || ev.key === "K") step(-1);
  });
  document.addEventListener("click", function (ev) {  // 页内的 # 链接，见 jump
    var a = ev.target.closest ? ev.target.closest('a[href^="#"]') : null;
    if (!a || ev.defaultPrevented || ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault();
    jump(a.getAttribute("href"));
  });
  window.addEventListener("hashchange", function () { addr = location.hash; route(); });   // 地址被人改了，或者前进后退了

  /* ───────── 房间外观、开灯关灯 ─────────
     面板把插件页关在沙盒里，存不了本地，所以选了哪套外观、关没关灯都记在后端（按后台账号记）。
     单独打开静态稿时，设计系统自己会记在浏览器本地，这里多问一句也无妨。
     关灯记的是「和面板不一样」的那种选择：选回和面板一样，后端就不记了，往后跟着面板走。 */
  var quietLook = false;
  document.addEventListener("starboard:look", function (ev) {
    if (quietLook || !S.boot) return;
    call("panel", { action: "look", look: ev.detail }).catch(function () {});   // 没记住也不要紧，这一次照样用
  });
  document.addEventListener("starboard:shade", function (ev) {
    if (S.boot) call("panel", { action: "shade", shade: ev.detail }).catch(function () {});
  });

  /* ───────── 自己刷新 ─────────
     每隔一会儿重读一次总览，把眼前这一页悄悄换成新的：不变淡，不挪位置，不打断手上的事。
     · 读回来和上回一样的地方不动；记录列表有新的，只在顶上放一张小条，点了才换上来
     · 正在看的那条记录：表单里有没保存的改动，或者焦点正在它上面，就先不换
     · 她正在处理某一句话的时候读得勤一些；连着读不到就越等越久
     · 页面不在前台、开着确认框或菜单、正在回放、刚打过字、选着一段字的时候先不读
     右上角刷新键的那一圈是倒计时。根上写了 data-still 就不自己刷新（拍截图的时候用）。 */
  var EVERY = 20000, SOON = 5000, HOLD = 1500, lastKey = 0;
  var live = { timer: 0, due: 0, fails: 0, busy: false, why: "" };
  function bootSig(res) {                             // 总览里除了钟点以外的东西。歇多久、安静多久按分钟算，免得每秒都算变了
    return JSON.stringify(res, function (k, v) {
      return k === "now" || k === "uptime_s" ? 0 : k === "left" || k === "quiet_left" ? Math.ceil(v / 60) : v;
    });
  }
  function take(res, was) {                           // 收下一份总览。was 是原来看的那间分所，还在就接着看它
    var i;
    extensionPages(res.pages);
    S.boot = res; S.snap = res.snapshot; S.at = Date.now(); S.sig = bootSig(res);
    S.room = firstRoom();
    for (i = 0; was && i < res.rooms.length; i++) if (keyOf(res.rooms[i]) === was) S.room = i;
  }
  function inFlight() {                               // 眼前有没有一句话还在路上
    return S.page === "home" ? S.home.live : S.page === "patrol" ? S.patrol.live || S.patrol.items.some(nowOf) : false;
  }
  function held() {                                   // 现在为什么不读。null 是可以读；空字符串是等一下就好，不用说
    var sel = window.getSelection ? window.getSelection() : null, name;
    if (document.documentElement.hasAttribute("data-still")) return "这一页设成了不自己刷新";
    if (dlg.open) return "开着确认框";
    if (!menu.hidden) return "开着分所菜单";
    if ($$(".sb-route").some(function (f) { return f.sbStop; })) return "正在回放";
    if (Date.now() - lastKey < 8000) return "刚刚在打字";
    if (sel && !sel.isCollapsed && app.contains(sel.anchorNode)) return "页面上选着一段字";
    for (name in busy) if (busy[name]) return "";
    return null;
  }
  function ring(state, ms) {                          // 刷新键上的那一圈：wait 倒计时，busy 正在读，held 先停着，fault 上回没读到
    var every = Math.round((ms || 0) / 1000);
    reloadBtn.removeAttribute("data-live");
    reloadBtn.style.setProperty("--sb-wait", (ms || 0) + "ms");
    reloadBtn.getBoundingClientRect();                 // 让倒计时从头走
    reloadBtn.setAttribute("data-live", state);
    reloadBtn.title = state === "held" ? "刷新。自动刷新先停着：" + live.why : state === "fault" ? "刷新。上一次自动刷新没有读到，过一会儿再试" :
      state === "busy" ? "正在读" : "刷新。每 " + every + " 秒自己读一次";
  }
  function plan(ms) {
    clearTimeout(live.timer);
    if (ms == null) ms = live.fails ? Math.min(EVERY * Math.pow(2, live.fails), 160000) : inFlight() ? SOON : EVERY;
    live.due = Date.now() + ms;
    live.why = "";
    live.timer = setTimeout(tick, ms);
    ring(live.fails ? "fault" : "wait", ms);
  }
  function hurry() {                                  // 一页摆完才知道眼前有一句还在路上：那就别等满一轮
    if (live.timer && !live.fails && inFlight() && live.due - Date.now() > SOON) plan(SOON);
  }
  function tick() {
    var why = held();
    live.timer = 0;
    if (document.hidden) return;                       // 回到前台再说，见下面的 visibilitychange
    if (why === null) { softly(); return; }
    if (why && why !== live.why) { live.why = why; ring("held"); }
    live.timer = setTimeout(tick, HOLD);
  }
  function softly() {
    var mine = latest("boot"), was = keyOf(room()), page = S.page, seen = epoch;
    live.busy = true;
    live.why = "";
    ring("busy");
    call("panel", { action: "boot" }).then(function (res) {
      var changed = bootSig(res) !== S.sig;
      if (!mine() || seen !== epoch) return null;      // 这期间有人自己点了刷新、换了页或者分所：以他的为准
      take(res, was);
      if (keyOf(room()) !== was || S.page !== page) { drawShell(); return show(S.page); }   // 原来看的那间分所不在了（多半是插件重启过）：整页照新的摆
      if (changed) drawShell();
      return SOFT[page] ? SOFT[page](seen, changed) : null;
    }).then(function () { live.fails = 0; }, function () { live.fails += 1; }).then(function () {
      live.busy = false;
      if (!document.hidden) plan();
    });
  }
  function softHome(seen, changed) {
    var page = pageOf("home"), at = page.contains(document.activeElement) ? document.activeElement.getAttribute("href") : "";
    if (changed) drawHome(); else slot("home-since").textContent = sinceText();
    SB.refresh(page);
    return drawRecent(true).then(function () {
      SB.refresh(page);
      if (at && !page.contains(document.activeElement)) refocus(page, 'a[href="' + at + '"]');
    });
  }
  function softPatrol(seen) {
    var p = S.patrol, on = !!roomId();
    if (on === slot("patrol-on").hidden) return quietly("patrol", renderPatrol);   // 记录从看不了变成看得了，或者反过来：整页照新的摆
    if (!on) return null;
    return Promise.all([
      queryRecords(p),
      call("panel", { action: "counts", group: roomId() })
    ]).then(function (both) {
      if (seen !== epoch) return null;
      var res = both[0], shown = p.items.map(function (r) { return r.id; }), ids = res.items.map(function (r) { return r.id; }), top = p.items[0];
      var same = ids.length === shown.length && ids.every(function (id, i) { return id === shown[i]; });
      var added = res.items.filter(function (r) { return shown.indexOf(r.id) < 0; });
      learn(res.items.map(function (r) { return r.nickname; }));
      tally(both[1]);
      if (same) {                                      // 还是这几条：哪一行变了换哪一行。总数变了，重摆一遍就有
        if (res.total !== p.total) putList(res, both[1].counts.all);
        else { p.items = res.items; res.items.forEach(swapRow); }
        news(0);
      } else if (top && added.length && added.every(function (r) { return r.at > top.at || (r.at === top.at && r.id > top.id); })) {
        // 多出来的都比眼前最新的一条还新：是新记录把这一页往下挤了。不替人挪，只说一声
        news(added.length < res.items.length ? added.length : -1);
      } else {                                         // 少了几条（在别处删了、过期了），或者原来是空的：照新的摆
        putList(res, both[1].counts.all);
        news(0);
        if (!p.id && res.items.length) return pick((res.items.filter(function (r) { return r.reply; })[0] || res.items[0]).id);
      }
      SB.refresh(slot("patrol-list"));
      return p.tab === "compare" ? drawCompare(true) : softDetail(seen);
    });
  }
  function softDetail(seen) {                         // 正在看的那一条。手上有没保存的改动，或者焦点正在它上面，就不换
    var p = S.patrol, box = slot("patrol-detail"), id = p.id;
    function busyWith() { return !!DRAFTS[draftKey(id)] || box.contains(document.activeElement); }
    if (!id || !p.sig || busyWith()) return null;
    return call("review", { action: "detail", group: roomId(), id: id }).then(function (res) {
      if (seen !== epoch || p.id !== id || busyWith() || sigOf(res.item) === p.sig) return;
      var open = $$("details", box).map(function (d) { return d.open; });   // 哪几环展开着，换完照旧
      drawDetail(res.item);
      $$("details", box).forEach(function (d, i) { if (i < open.length) d.open = open[i]; });
      SB.refresh(box);
    }, function () {});                                // 这一条读不到了：先不动，等人自己点
  }
  function softChips() {
    var box = slot("chips-detail"), at;
    if (chipsSig() === S.chips.sig) return null;
    at = $$("tbody button", box).indexOf(document.activeElement);
    return quietly("chips", renderChips).then(function () {
      var left = $$("tbody button", box);
      if (at >= 0 && left.length) left[Math.min(at, left.length - 1)].focus();
    });
  }
  var SOFT = { home: softHome, patrol: softPatrol, chips: softChips };   // 星图是随插件带的，不会自己变

  document.addEventListener("input", function () { lastKey = Date.now(); });
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { flush(); clearTimeout(live.timer); live.timer = 0; return; }
    if (S.boot && !live.busy) plan(Math.max(300, live.due - Date.now()));   // 离开得久了，回来马上读一次
  });
  window.addEventListener("pagehide", flush);

  /* ───────── 开始 ───────── */

  function boot(keep) {
    var mine = latest("boot"), was = keep && S.boot ? keyOf(room()) : "", box = slot("boot");
    function lift() { document.documentElement.removeAttribute("data-wait"); }   // 拉开幕布，见 index.html 开头
    epoch += 1;
    if (keep) ASKED = {};                              // 按了刷新：昵称和草稿也重新问一遍
    if (!S.boot) {                                    // 头一回：整页先说一句正在读
      $$("main[data-page]").forEach(function (m) { m.hidden = true; });
      box.hidden = false;
      fill(box, emptyBox("正在读星空板的读数"));
    }
    return call("panel", { action: "boot" }).then(function (res) {
      if (!mine()) return null;
      var first = !S.boot, shown;
      take(res, was);
      if (first) {                                     // 这个账号上次选的外观、关没关灯：赶在幕布拉开之前摆好，不先按默认的画一遍
        if (res.look && SB.look() !== res.look) { quietLook = true; SB.setLook(res.look); quietLook = false; }
        if (res.shade) SB.setShade(res.shade, true);
      }
      drawShell();
      var r = parse();
      if (r.page === "patrol" && r.id) S.patrol.id = r.id;
      shown = show(first ? r.page : S.page);
      lift();
      live.fails = 0;
      if (!document.hidden) plan();
      return shown;
    }, function (e) {
      if (!mine()) return;
      var text = String(e && e.message || "没有读到数据").replace(/[。.]$/, "");
      if (S.boot) {                                   // 刷新没成：原来的内容留着，在这一页最上面说一声
        var oops = $('[data-slot="oops"]', pageOf(S.page));
        oops.hidden = false;
        $("p", oops).textContent = "这次刷新没有成功：" + text + "。下面还是上一次读到的内容。";
        return;
      }
      fill(box, [emptyBox("没有连上星空板", text + "。"), el("div.pg-boot-again", null, el("button.sb-btn", { type: "button", "data-act": "boot" }, el("span", { text: "再试一次" })))]);
      lift();
    });
  }
  boot();
})();
