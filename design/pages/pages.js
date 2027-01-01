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
    patrol: { tab: "records", kind: "all", status: "all", model: "", mode: "", size: 30, q: "", page: 1, id: 0, items: [], total: 0, saved: 0, lost: null, pages: 1, news: 0, sig: "", cmp: "", live: false, retell: null,
              models: [], whole: 0, view: "", land: "", item: null },   // models 菜单里的模型名；whole 整间分所几条；view 列表上摆着的是哪一页；land 见 loadList；item 右边摆着的那一条
    chips: { tab: "members", q: "", sort: "recent", page: 1, who: "", dpage: 1, held: 1, experiences: 1, backlog: 1, sig: "" },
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
  /* 一长串标识（模型名、提供商 ID）。最后一个 / 后面的那一截是末尾，单独包起来加粗（设计系统的 .sb-id）。
     line：只能占一行的地方用，放不下先省前面那一截；不给就整串写出来，可以折行 */
  var LONG_ID = 30;                                   // 比这长的名字在对照表里单独占一行，不和名目挤在一起
  function idOf(text, line) {
    var s = String(text), cut = s.lastIndexOf("/") + 1;
    if (cut >= s.length) cut = 0;
    return el("span.sb-id" + (line ? ".is-line" : ""), null, [cut ? el("i", { text: s.slice(0, cut) }) : null, el("b", null, line ? el("bdi", { text: s.slice(cut) }) : s.slice(cut))]);
  }
  // 对照表里写模型名的那一行，名字长就换成上下排。kind 是前面的状态记号，不给就没有；没有名字的时候写 word
  function idFact(k, id, kind, word, fault) {
    if (!id) return word ? { k: k, node: state(kind, word), fault: !!fault } : null;
    return { k: k, node: kind ? el("span.sb-state.is-wrap", { "data-state": kind }, idOf(id)) : idOf(id), long: String(id).length > LONG_ID, fault: !!fault };
  }
  function bars(node, rows) {                         // rows：[[名字, 数, 指着它时的说明]]
    var top = Math.max.apply(null, rows.map(function (r) { return r[1]; }).concat([1]));
    fill(node, rows.map(function (r) {
      return el("li", { title: r[2] || null, style: "--v:" + Math.round(r[1] / top * 1000) / 10 }, [el("span", { text: r[0] }), el("i"), el("b", { text: comma(r[1]) })]);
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
  function refocus(node, sel, still) { var b = node.querySelector(sel); if (b) b.focus({ preventScroll: !!still }); return !!b; }   // still：只给焦点，不滚过去
  // 选中的那一行不在视野里，就把左边那一列滚过去。asked 见 pick：不是人点名要看的，只滚这一列，不动整页
  function reveal(list, asked) {
    var row = list.querySelector(".is-selected"), side = list.closest(".pg-records-scroll, .sb-split-side"), tall = window.innerHeight, a, b, strip, head, top, end, shown;
    if (!row || !side) return;
    a = row.getBoundingClientRect(); b = side.getBoundingClientRect(); top = b.top; end = b.bottom;
    strip = $(".sb-news-row:not([hidden])", side); head = strip ? strip.offsetHeight + 6 : 8;   // 顶上贴着「有新记录」那张小条的话，让开它
    // 人一条条往下按的时候，还要看屏幕：窗口没往下滚，列表的下半截就在屏幕外面，只有露着的那一截算数
    shown = asked && Math.min(end, tall) - Math.max(top, 0) > 150;
    if (shown) { top = Math.max(top, 0); end = Math.min(end, tall); }
    if (a.top < top + head) side.scrollTop -= top + head - a.top;
    else if (a.bottom > end - 8) side.scrollTop += a.bottom - end + 8;
    a = row.getBoundingClientRect();
    if (shown && a.bottom > tall) window.scrollBy(0, a.bottom - tall + 8);   // 列表已经滚到底了，剩下的由窗口滚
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
              "未接续上轮": "不算接着刚才那段对话", "未取得图注": "图没有显出来，不知道画的是什么",
              "未通过主动搭话过滤": "本地规则看下来，这句没有可以插话的由头", "重复追问": "同一句话刚刚处理过，不再走一遍",
              "合并原发言人的补充": "对方紧接着又补了一句，合到后面那句一起看", "原发言人已收回问题": "对方说了「不用了」「解决了」这一类的话",
              "已有回应": "已经有人引用原话答了，或者对方直接来叫她了", "上下文已变化": "隔得太久，或者那段对话已经换了",
              "复核发现已有回答或前提改变": "写好以后又核对了一遍：已经有人答过，或者前提变了", "复核发现图片视角、事实或接话时机不合适": "写好以后又核对了一遍：没看准图里是谁的视角、说错了事实，或者这时候接话不合适",
              "图片已并入同一位群友的分享": "她正在看对方刚才发的那条，这张图并过去一起看", "判断模型认为没有接续上句": "判断模型看过，认为不是在接着跟她说",
              "本群正在起草另一句": "她正在给群里写另一句，一次只写一句", "本群上一条消息仍在判断": "上一句还没有判断完，这一句没排上",
              "会话模型不可用": "这个会话没有可以用的对话模型", "会话设有唤醒前缀": "这个会话设了唤醒前缀，不带前缀的话不接", "缺少会话上下文": "会话换过了，或者找不到原来那段",
              "超时": "等模型回话超过了时限", "请求未完成": "请求中途出了错，没有写完", "会话已中止": "插件停用或者重载了，这一句没有做完" };
  // 回路图上每一环底下只放得下几个字，太长的原因在那里换个短的说法
  var SHORT = { "复核发现已有回答或前提改变": "已经不用发了", "复核发现图片视角、事实或接话时机不合适": "说得不合适", "图片已并入同一位群友的分享": "并到前一条", "判断模型认为没有接续上句": "不是接着聊", "本群上一条消息仍在判断": "没排上", "本群正在起草另一句": "正在写别的",
                "合并原发言人的补充": "并到后一句", "原发言人已收回问题": "对方收回了", "未通过主动搭话过滤": "没有由头", "未进入主动搭话候选": "没进候选", "技术话题不主动插话": "技术话题",
                "提到名字但未触发对话": "只提到名字", "搭话与主模型不一致": "搭话模型不同", "会话设有唤醒前缀": "没带唤醒前缀" };
  // 起草写到哪儿停下的：后端记的词 → 流水上的说法、气泡上的说法
  var WROTE = { "完整草稿": ["写完了", "写完了，没有发出"], "部分草稿": ["只写了一部分", "只写了一部分，没有发出"], "未收到正文": ["还没收到正文"], "未开始起草": ["还没动笔"] };
  // 模型名是从哪来的：后端记的词 → [状态记号, 气泡底下的说法, 流水里的说法]
  var FROM = { "供应商返回": ["on", "供应商返回的名字", "供应商返回的名字"],
               "搭话配置": ["wait", "搭话设置里写的，供应商没有报名字", "供应商没有报名字，记的是搭话设置里写的"],
               "会话配置，可能回退": ["wait", "会话设置里写的，供应商没有报名字", "供应商没有报名字，记的是会话设置里写的。中途换过备用模型的话，这里看不出来"] };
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

  /* 只用后端选中的那一轮。早期记录可能只有接话关系，也可能连关系都没有。 */
  function threadOf(d) {
    var dec = d.decision || {}, rel = dec["接话关系"], gap = dec["间隔消息"], by = dec["续聊依据"];
    if (!rel) return null;
    var fresh = rel === "新群友加入", far = gap == null ? "" : gap ? "，和那句回复隔了 " + gap + " 条别的消息" : "，紧接着她上一句";
    if (d.kind === "silent") return { brief: (fresh ? "原来不在那段对话里的人说的" : "原来就在聊的人说的") + far, by: "" };   // 像是接话，最后没有接
    return {
      brief: (fresh ? "新加入的群友，接她和别人聊的那一段" : "原来就在跟她聊的人，接着那一段往下说") + far,
      by: by === "模型复核" ? "判断模型看过，是在接她的话。" : by ? "本地规则就认得出来，没有问模型。" : ""
    };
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
    var later = dec["起草期间新消息"], thread = threadOf(d);
    var basis = String(d.evidence || "").replace("\n【判断时的理解，供复盘】" + dec["话题理解"], "");   // 末尾这句和「话题理解」是同一句，只写一处
    var link = [fact("接话关系", dec["接话关系"]), dec["间隔消息"] != null && fact("间隔消息", dec["间隔消息"] ? dec["间隔消息"] + " 条（笑一声、应一声的不算）" : "没有，紧接着她上一句"),
                fact("续聊依据", dec["续聊依据"])];
    if (thread && d.previous) {
      link.push(fact("上一轮 · " + d.previous.nickname, d.previous.text, true),
                fact("小绘当时说", d.previous.reply, true));
    }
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
      var s = step(muted ? "muted" : "skipped", "done", SHORT[why] || why || "没有接", WHY[why] || why || "这一句不接", [fact("原因", why)].concat(more || []));
      if (wrote && !muted) s.name = "没发";              // 动过笔的，不算只在旁边听
    }
    function verdict(sum, st, name, more) {            // 判断这一环：怎么判的、花了多少在 trace 里
      step("planner", st || "done", name, sum, [way, trace.planner && fact("她的意思", trace.planner.note), fact("话题理解", dec["话题理解"], true)]
        .concat(more || [], !wrote && dec["候选得分"] != null && fact("判断依据", basis, true)));   // 动过笔的，依据摆在「起草」那一环
    }
    function draft(bad) {
      var now = live === "requests", gone = lost === "requests";
      var how = WROTE[dec["起草状态"]], result = how ? how[0] : dec["起草状态"] || (d.stage === "已撤销" && !d.draft ? "没有留下正文" : "写好了");
      var from = FROM[dec["模型依据"]], whole = d.reply || dec["起草状态"] === "完整草稿";
      var s = step("requests", bad ? "fault" : now ? "now" : gone ? "todo" : "done", bad || (now ? "进行中" : gone ? "没有下文" : MODE[d.mode] || result),
        bad ? "没有写成，" + (trace.requests && trace.requests.fault || bad) : now ? "正在写" : gone ? LOST : result, [
          fact("回答口吻", MODE[d.mode]),
          fact("请求结果", dec["请求结果"] === "恢复成功" ? "输入拦截后，仅带当轮内容重试成功" : dec["请求结果"]),
          fact("本轮群记忆", dec["本轮群记忆"], true), fact("精简上下文", dec["精简上下文"]), fact("浏览器", dec["浏览器"]),
          idFact("模型", d.model), idFact("配置模型", dec["配置模型"]),
          fact("模型依据", (from ? from[2] : dec["模型依据"] || "") + (dec["配置模型"] ? "。和配置里写的不一样，不等于换了模型，各家报的名字和前缀常常不同" : ""), true),
          later != null && fact("起草期间新消息", later ? later + " 条，从听到这句算起" + (whole && !trace.recheck ? "，没有触发复核" : "") : "没有"), fact("回复方式", dec["回复方式"]), fact("提示词版本", d.prompt_version),
          !judged && fact("接话方向", dec["接话方向"], true),
          dec["预注入片段数"] != null && fact("带上的设定", dec["预注入片段数"] + " 段"), fact("取证路径", dec["取证路径"]),
          dec["设定工具请求"] != null && fact("又去翻了设定", dec["设定工具请求"] + " 次"),
          spent && fact("弦能", comma(spent) + "（新输入 " + comma(dec["输入未缓存"] || 0) + "，缓存命中 " + comma(dec["输入缓存"] || 0) + "，输出 " + comma(dec["输出"] || 0) + "）", true),
          fact("给她的依据", basis, true), !d.reply && !showDraft(d) && fact("起草内容", d.draft, true)
        ]);
      if (spent) s.cost = kilo(spent) + " 弦能";
    }

    step("observed", "done", clock(d.at, true), "收到一句话", [fact("时间", monthDay(d.at) + " " + clock(d.at, true)), fact("引用了", d.quote, true)]).meta = clock(d.at, true);
    if (d.caption || d.vision_model || d.reason === "未取得图注") {
      step("vision", d.caption ? "done" : "fault", d.caption ? "看懂了" : "没显出来", d.caption ? "把图变成了一句话" : "没有得到图注",
        [idFact("识图模型", d.vision_model), fact("影像所见", d.caption, true)]);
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
          if (trace.planner) verdict(trace.planner.note === "判断中撤销" ? "还在判断的时候就撤销了" : trace.planner.note || "判断完，还没动笔就撤销了", "done", "没起草");
          step("cancelled", "done", SHORT[d.reason] || d.reason, WHY[d.reason] || d.reason, [fact("原因", d.reason), fact("停在哪", "还没动笔")]);
          return steps;
        }
        var bad = JUDGE_FAULT.indexOf(out) >= 0, limit = out === "判断次数上限" || out === "本群上一条消息仍在判断";
        if (judged && (bad || limit || out === "保持旁听")) {
          var what = trace.planner && trace.planner.fault || out;
          verdict(bad ? "判断没有做成：" + what : limit ? WHY[out] : score < line ? "得分没到开口线，或者判断下来不用接" : "判断下来不用接",
            bad ? "fault" : "done", bad ? what : limit ? SHORT[out] || "次数用完" : "不用接", [bad && fact("出了什么事", what)]);
          step("skipped", "done", bad ? "没接" : SHORT[out] || out, bad ? "判断没有做成（" + what + "），这一句按旁听处理" : WHY[out] || "这一句不接", [fact("原因", out)]);
          return steps;
        }
        quiet(out || d.reason);
        return steps;
      }
      if (judged) verdict("判断下来值得接", "done", "值得接", [fact("接话方向", dec["接话方向"], true)]);
      var broke = !d.reply && (out === "超时" || out === "请求未完成") ? out : "";
      draft(broke);
      if (trace.recheck) {                            // 这句之后又来了和它有关的消息，或者说的是一张图：写完再让判断模型看一眼，还适不适合发
        var again = trace.recheck, said = again.note || "", down = !!again.fault || /不可用/.test(said), no = !down && !!said && said !== "按原消息发送", late = /已有回答|前提/.test(said);
        step("recheck", down ? "fault" : "done", down ? again.fault || "没有做成" : no ? late ? "不用发了" : "不合适" : "还能发",
          (later ? "这句之后又来了 " + later + " 条消息，" : "") + (down ? "发之前想再核对一遍，没有做成，就照写好的处理" : no ? "发之前核对了一遍：" + (late ? "已经有人答过，或者前提变了" : said) : "发之前核对了一遍，还适合发"),
          [fact("复核结果", said), fact("出了什么事", again.fault)]);
      }
      if (d.reply) step("posted", "done", "已发送", "发到群里了" + (dec["回复方式"] !== "引用原消息" ? "" : (later ? "。中间隔了别的话" : "") + "，引用着原话发的"), [fact("状态", d.stage)]);
      else if (live === "posted") step("posted", "now", "正在发", "写好了，正在发出");
      else if (lost === "posted") step("posted", "todo", "没有下文", LOST);
      else if (cut) step("cancelled", "done", SHORT[d.reason] || d.reason, WHY[d.reason] || d.reason, [fact("原因", d.reason)]);
      else if (broke) step("skipped", "done", "没接", (WHY[out] || "没有写成") + "，这一句按旁听处理", [fact("原因", out)]);
      else if (out === "内容过于相似") step("repeat", "done", "太像了", WHY[out], [fact("原因", out)]);
      else quiet(out || d.reason);
      return steps;
    }

    if (d.kind !== "silent") {                        // 有人叫她，或者还在刚才那段对话里
      if (d.stage === "已合并") {
        step("direct", "done", "同题合答", "和同一话题的提问一起回", d.merged ? [
          fact("一起问的", d.merged.nickname + "　" + d.merged.text, true), fact("回答进度", d.merged.stage)
        ] : []);
        return steps;
      }
      if (dec["同题提问"]) link.push(fact("同题合答", dec["同题提问"] + " 条提问"));
      var head = action === "summon" ? "greetings" : d.kind === "followup" ? "followups" : "direct";
      step(head, "done", action === "hush_reply" ? "要求安静" : head === "greetings" ? "喊了她一声" : head === "followups" && dec["接话关系"] || MODE[d.mode] || "",
        head === "direct" ? "有人叫她" : head === "followups" ? thread ? thread.brief : "还在刚才那段对话里，不用再叫名字" : "没带 @ 喊了她一声",
        [fact("动作", ACTION[action] || CUE[action] || action), fact("回答口吻", MODE[d.mode])].concat(link));
      if (trace.planner) verdict("问过判断模型，是在接着跟她说", "done", "是接着聊");
      if (passedBy(d)) { quiet(d.reason); return steps; }
      if (d.search) {
        var parts = d.search.split(" · "), got = /获取到|命中/.test(parts[1] || "");
        step("search", "done", got ? "查到了" : "没查到", "先去网上查了一下", [fact("来源", parts[0]), fact("结果", parts[1]), fact("经过", trace.search && trace.search.note, true)]);
      }
      if (d.stage === "请求未完成") { draft(d.reason || d.stage); return steps; }
      if (wrote || !d.reply) draft("");               // 现成的那句问候不过模型，就没有起草这一环
      var sending = live === "send", unsent = lost === "send";
      step("send", d.reply ? "done" : sending ? "now" : "todo", d.reply ? "已发送" : sending ? "正在发" : unsent ? "没有下文" : "还没到",
        d.reply ? "发到群里了" : sending ? "写好了，正在发出" : unsent ? LOST : "", [d.reply || unsent ? fact("状态", d.stage) : null]);
      return steps;
    }

    if (thread) step("followups", "done", "像是接话", thread.brief, link);
    if (trace.planner) {                               // 像是续聊，问过判断模型才决定不接
      var fault = trace.planner.fault || (JUDGE_FAULT.indexOf(d.reason) >= 0 && d.reason);
      if (fault) verdict("判断没有完成，" + fault, "fault", fault);
      else if (trace.planner.note === "接着聊") verdict("判断模型同意续聊", "done", "接着聊");
      else verdict("问过判断模型，它说不用接", "done", "不用接");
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
    return el("ol.sb-flow.is-told", null, steps.map(function (s) {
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
  /* 弹出的小菜单整页只有一张，谁点开的记在 menuBtn 里：换分所用它，选回复模型也用它。
     list：选项是一长串字的那种（.sb-menu.is-list）。不比点开它的按钮窄，一项可以折成几行，项多了自己滚，最下面可以带一句说明 */
  var menuBtn = null;
  function popMenu(btn, label, items, list, note) {
    var box = btn.getBoundingClientRect(), on;
    closeMenu();
    menuBtn = btn;
    menu.setAttribute("aria-label", label);
    menu.classList.toggle("is-list", !!list);
    menu.style.minWidth = list ? Math.min(box.width, window.innerWidth - 16) + "px" : "";
    fill(menu, [items, note ? el("p.sb-menu-note", { text: note }) : null]);
    menu.hidden = false;
    menu.scrollTop = 0;
    menu.style.left = Math.max(8, Math.min(box.left, window.innerWidth - menu.offsetWidth - 8)) + "px";
    menu.style.top = Math.max(8, Math.min(box.bottom + 6, window.innerHeight - menu.offsetHeight - 8)) + "px";
    btn.setAttribute("aria-expanded", "true");
    SB.refresh(menu);
    on = menu.querySelector(".is-on") || menu.querySelector("button");
    if (on) on.focus();
  }
  function openMenu() {
    popMenu(roomBtn, "分所", rooms().map(function (r, i) {
      return el("button" + (i === S.room ? ".is-on" : ""), { type: "button", role: "menuitemradio", "aria-checked": String(i === S.room), "data-room": i },
        [num("NO." + pad(i + 1), true), el("span.sb-name", { text: nameOf(r) }), el("small", { text: r.room ? comma(r.records) + " 条记录" : "没有记录" })]);
    }));
  }
  function closeMenu(back) {
    var btn = menuBtn;
    if (menu.hidden) return;
    menu.hidden = true;
    menuBtn = null;
    if (!btn) return;
    btn.setAttribute("aria-expanded", "false");
    if (back) btn.focus();
  }
  function setRoom(i) {
    if (i === S.room) return;
    S.room = i;
    S.patrol.page = 1; S.patrol.id = 0; S.patrol.kind = "all"; S.patrol.status = "all"; S.patrol.q = ""; S.patrol.model = ""; S.patrol.mode = ""; S.patrol.item = null; S.patrol.lost = null;
    S.chips.page = 1; S.chips.who = ""; S.chips.q = ""; S.chips.dpage = 1;
    S.chips.held = 1; S.chips.experiences = 1; S.chips.backlog = 1;
    slot("chips-pending").open = false;
    fill(slot("chips-backlog"), []);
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
  // 没存上、人又走开了的那一条复盘：在这一页最上面说，一直留到回去看它。接着往下审也不会被盖掉。
  // 还看着它的时候不用说，表单底下写着；它的改动已经存好、改回去或者删掉了，也就没什么可说的
  function tellLost() {
    var lost = S.patrol.lost;
    if (!lost || lost.id === S.patrol.id || !DRAFTS[draftKey(lost.id)]) return false;
    oops("patrol", "没存上", [lost.text, el("a.sb-link", { href: "#patrol/" + lost.id, text: "回去再存一次" })]);
    return true;
  }
  function oops(name, title, kids) {                  // 每一页最上面都备着的那条提示
    var box = $('[data-slot="oops"]', pageOf(name));
    $("b", box).textContent = title;
    fill($("p", box), kids);
    box.hidden = false;
  }
  // 重画一页，或者其中一块。期间这一页标成「忙」（样式里过一会儿才变淡，回得快就不闪）；没读到的话，原因写在这一页最上面
  var busy = {}, epoch = 0;                           // epoch：有人动过页面的次数。自己刷新读回来时发现它变了，就不往上摆
  function redraw(name, work, entering) {            // entering：刚换到这一页，大块按位置先后进场（自己刷新、页内重画都不放）
    var page = pageOf(name);
    busy[name] = (busy[name] || 0) + 1;
    epoch += 1;
    page.setAttribute("aria-busy", "true");
    return Promise.resolve().then(function () {
      var doing = (work || RENDER[name])();
      SB.refresh(page);                                // 已经摆上去的先画出来（数字、回路），不等还在路上的那几块
      if (entering) SB.enter(page, ".pg-panel.is-tight,.pg-scroll,.pg-stack");
      return doing;
    }).then(function () { $('[data-slot="oops"]', page).hidden = !(name === "patrol" && tellLost()); }, function (e) {
      oops(name, "没读到", String(e && e.message || "没有读到数据").replace(/[。.]$/, "") + "。点右上角的刷新再试一次。");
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
      else if (r.id !== S.patrol.id) redraw("patrol", function () { return pick(r.id, true); });
      else face(true);                                 // 点的就是右边摆着的这一条：窄屏上把它滚到眼前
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
    var queue = r.digest || {};
    if (r.digest_failures) notes.push("意识海连续失败 " + r.digest_failures + " 次，最近一次" + (queue.last_error || "请求未完成") + "。待整理 " + n(queue.pending) + " 条。");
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
      idFact("对话模型", r.chat, r.chat ? "on" : "wait", "没有读到"),
      idFact("搭话模型", B.chime, B.chime ? "on" : noChime ? "fault" : "wait", "没有配", noChime),
      idFact("判断模型", local ? "" : B.planner.id, local ? "wait" : noJudge ? "fault" : "on", local ? "本地判断，不用模型" : PLANNER[set.planner_mode] || "没有配", noJudge),
      idFact("识图模型", r.vision, r.vision ? "on" : "wait", "没有单独配")
    ]);
    fillKv(slot("home-sources"), !set.search_enabled ? [{ k: "联网预查", v: "没有打开" }] : !B.sources.length ? [{ k: "来源", node: state("fault", "一个能用的都没有"), fault: true }] :
      B.sources.map(function (s) {
        return { k: s.label, node: state(s.resting ? "fault" : s === using ? "on" : "wait", s.resting ? s.resting + " · 还要歇 " + wait(s.left) : s === using ? "在用" : "备用"), fault: !!s.resting };
      }));

    // 没开口的去向。长的原因换成短说法，免得截掉半句
    fill(slot("home-quiet"), ["skipped", "muted", "cancelled", "repeat"].map(function (k) {
      return el("span.pg-count", null, [el("span.sb-tag", { "data-stage": k, text: STAGE[k] }), el("b", { text: comma(c[k]) })]);
    }));
    bars(slot("home-reasons"), Object.keys(g.reasons).map(function (k) { return [SHORT[k] || k, g.reasons[k], WHY[k] || k]; }).sort(function (a, b) { return b[1] - a[1]; }).slice(0, 8));

    // 下面三栏
    var s = g.search, extra = Object.keys(s).filter(function (k) { return ["attempts", "hits", "miss"].indexOf(k) < 0 && s[k]; });
    fillKv(slot("home-search"), [
      { k: "试了", v: n(s.attempts) + " 次" }, { k: "查到", v: n(s.hits) + " 次" }, { k: "没查到", v: n(s.miss) + " 次" },
      extra.length ? { k: "没查到是因为", v: extra.map(function (k) { return k + " " + s[k]; }).join("，"), long: true } : null
    ]);
    var im = g.images;
    var costs = g.costs || {}, faults = g.faults || {}, input = n(t.input_other) + n(t.input_cached);
    fillKv(slot("home-costs"), [
      { k: "对话输入缓存命中率", v: input ? (100 * n(t.input_cached) / input).toFixed(1) + "%" : "暂无回报" },
      { k: "对话", v: comma(input + n(t.output)) },
      { k: "判断 / 复核", v: comma(costs["判断"]) + " / " + comma(costs["复核"]) },
      { k: "主动搭话", v: comma(costs["搭话"]) },
      { k: "摘要", v: comma(costs["摘要"]) },
      { k: "图片补读", v: im.reported ? comma(im.tokens) : "暂无回报" }
    ]);
    fillKv(slot("home-faults"), [{ k: "待整理 / 隔离", v: comma(queue.pending) + " / " + comma(queue.held) },
      queue.error_at && { k: "上次整理失败", v: queue.last_error, small: when(queue.error_at) }
    ].concat(Object.keys(faults).map(function (key) { return { k: key, v: faults[key] + " 次" }; })));
    fillKv(slot("home-images"), [
      { k: "收到", v: n(im.seen) + " 张" }, { k: "显影", v: n(im.caption) + " 张" }, { k: "没显出来", v: n(im.failed) + " 张", fault: im.failed > 0 },
      { k: "追问图里的事", v: n(im.follow) + " 次" }, { k: "定向看图", v: n(im.targeted) + " 次" },
      { k: "图注复用", v: n(im.reused) + " 次" }, { k: "缩小 / 暂缓", v: n(im.resized) + " / " + n(im.deferred) }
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
    putFilters();
    // 先要到这里的昵称和没保存的复盘（各问一次），列表一摆出来就认得人，也标得出哪几条没保存
    return Promise.all([names(), drafts()]).then(function () {
      return Promise.all([loadList(true), p.tab === "compare" ? drawCompare() : null]);
    });
  }

  /* 筛选。「类型」那排牌子和页首四个数，数的都是整间分所；列表上面那一行，数的是筛出来的 */
  function narrowed() { var p = S.patrol; return !!(p.model || p.mode || p.status !== "all" || p.q.trim()); }   // 牌子以外还有没有别的筛选
  function filtered() { return S.patrol.kind !== "all" || narrowed(); }
  function putFilters() {                             // 几个筛选框照着 S.patrol 摆
    var p = S.patrol;
    slot("patrol-status").value = p.status;
    slot("patrol-mode").value = p.mode;
    slot("patrol-size").value = p.size;
    slot("patrol-q").value = p.q;
    drawModel();
  }
  function viewOf() { var p = S.patrol; return JSON.stringify([roomId(), p.kind, p.status, p.model, p.mode, p.q.trim(), p.size, p.page]); }   // 现在要看的是哪一页。和 p.view（列表上摆着的）不一样，就是还在读
  function refilter() { S.patrol.page = 1; unpin(); return redraw("patrol", loadList); }   // 换了筛选：从第一页看起
  function clearFilters() {                           // 每页几条不算筛选，不动它
    Object.assign(S.patrol, { model: "", mode: "", status: "all", kind: "all", q: "" });
    putFilters();
    return refilter();
  }

  /* 回复模型：选项是这间分所的记录里出现过的模型名，按整串筛。名字常常很长，前面还带着好几层提供商，
     所以按钮上放不下的时候省前面、留末尾；点开的菜单里每一个都写全，键盘和手指都点得到 */
  function modelWord(id) { return id === "" ? "全部模型" : id === "__none" ? "未记录" : ""; }
  function drawModel() {
    var btn = slot("patrol-model"), id = S.patrol.model, word = modelWord(id);
    fill(btn, word ? el("span", { text: word }) : idOf(id, true));
    btn.title = word ? "" : id;
  }
  function openModels() {
    var p = S.patrol, list = p.models.slice();
    if (!modelWord(p.model) && list.indexOf(p.model) < 0) list.push(p.model);   // 正筛着的这个，记录刚好都过期了也留着
    popMenu(slot("patrol-model"), "回复模型", ["", "__none"].concat(list).map(function (id) {
      var on = id === p.model, word = modelWord(id);
      return el("button" + (on ? ".is-on" : ""), { type: "button", role: "menuitemradio", "aria-checked": String(on), "data-model": id },
        word ? [word, id ? el("small", { text: "她没开口的，和早先没记下的" }) : null] : idOf(id));
    }), true, list.length > 1 ? "一字不差才算同一个。前缀不同的两个名字，也可能是同一个模型。" : "");
  }
  function setModel(id) {
    if (id === S.patrol.model) return;
    S.patrol.model = id;
    drawModel();
    refilter();
  }

  function tally(sum) {                               // 整间分所的几个数：页首四个、筛选牌子上的，还有菜单里的模型名
    var p = S.patrol, n = sum.counts;
    p.models = sum.models || [];
    p.whole = n.all;
    stats(slot("patrol-stats"), [["记录", "Records", n.all], ["她开了口", "She spoke", sum.spoke], ["已复盘", "Reviewed", sum.reviewed], ["已批准", "Approved", sum.approved]]);
    chips(slot("patrol-kinds"), ["all", "chime", "direct", "followup", "near", "idle"].map(function (k) { return [k, KIND[k], n[k]]; }), p.kind, function (k) {
      p.kind = k;
      refilter();
    });
    slot("patrol-kinds-note").hidden = !narrowed();
  }
  function putList(res) {                             // 左边那一列：记录和翻页。焦点原来在哪一行，摆完还在那一行
    var p = S.patrol, list = slot("patrol-list"), box = slot("patrol-scroll"), at = list.contains(document.activeElement) ? document.activeElement.closest(".sb-row") : null;
    var view = viewOf(), top = view === p.view ? box.scrollTop : 0;
    p.items = res.items; p.total = res.total; p.pages = Math.max(1, Math.ceil(res.total / p.size)); p.view = view;
    if (res.items.length) listOf(list, res.items, res.total, p.id);
    else fill(list, !p.whole ? emptyBox("还没有记录") : [emptyBox("没有符合条件的记录", "整间分所一共 " + comma(p.whole) + " 条，放宽条件再看看。"),
      el("div.pg-list-foot", null, el("button.sb-link", { type: "button", "data-act": "clear", text: "清空筛选" }))]);
    drawPager();
    box.scrollTop = top;                               // 换了一页、换了筛选，从头看起；还是这一页，停在原来滚到的地方
    if (at) refocus(list, '.sb-row[data-id="' + at.getAttribute("data-id") + '"] .sb-row-hit', true);
  }
  // 列表上面那一行（筛出几条、第几页），和列表末尾的「下一页」
  function drawPager() {
    var p = S.patrol, input = slot("patrol-page"), prev = slot("patrol-prev"), next = slot("patrol-next"), total = slot("patrol-total"), foot = slot("patrol-foot");
    var on = document.activeElement, say = (filtered() ? "筛出 " : "共 ") + comma(p.total) + " 条", all = filtered() ? "整间分所 " + comma(p.whole) + " 条" : "";
    if (total.textContent !== say + all) fill(total, [el("b", { text: say }), all ? el("small", { text: all }) : null]);
    input.max = p.pages;
    if (on !== input) input.value = p.page;            // 正在里面打页码的时候不动它
    slot("patrol-pages").textContent = "/ " + p.pages;
    prev.disabled = p.page <= 1;
    next.disabled = p.page >= p.pages;
    // 刚按的那个翻到头变灰了：焦点换到另一个，两个都灰了就放到页码上，不让它丢
    if ((on === prev || on === next) && on.disabled) (prev.disabled ? next.disabled ? input : next : prev).focus();
    foot.hidden = p.page >= p.pages;
    fill(foot, foot.hidden ? null : el("button.sb-link", { type: "button", "data-act": "next", text: "接着看第 " + (p.page + 1) + " 页" }));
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
  /* 读一遍列表，摆到左边，再定右边看哪一条。p.land 是这一回指定好的：
       "top" / "end"  J、K 走到一页的头尾，接着翻页：落在这一页里比眼前这条早（晚）的头一条。
                      平常就是页头、页尾；审着审着进了新记录，整页往下挤过，刚看过的那几条就跳过去
       "stay"         还看眼前这一条，不在列表里也看（刚保存过，可能已经不符合筛选了）
       一个数          排在第几的那一条（刚删掉一条，看补上来的）
     没有指定，就看地址里钉着的、有没保存的改动的、还在列表里的；都不是，再挑一条。
     again：右边那一条也要重新读一遍（true，或者只在它是这个编号的时候）。
     不给的话，还是同一条就不重摆：换筛选、翻页的时候，手上可能正写着期望回复 */
  function loadList(again) {
    var p = S.patrol, mine = latest("list");
    // 「没开口」的两半（想接没接、旁听）记录接口筛不出来，走面板自己的 records
    return Promise.all([
      queryRecords(p),
      call("panel", { action: "counts", group: roomId() })
    ]).then(function (both) {
      if (!mine()) return null;
      var res = both[0], rows = res.items, pages = Math.max(1, Math.ceil(res.total / p.size)), land = p.land, want, list = slot("patrol-list");
      if (p.page > pages) { p.page = pages; return loadList(again); }   // 删到这一页空了，或者换了每页条数：退回最后一页
      p.land = "";
      learn(rows.map(function (r) { return r.nickname; }));
      tally(both[1]);
      if (land === "top" || land === "end") want = p.item && beyond(rows, p.item, land === "top" ? 1 : -1) || rows[land === "top" ? 0 : rows.length - 1];
      else if (typeof land === "number") want = rows[Math.min(land, rows.length - 1)];
      want = want ? want.id : land === "stay" ? p.id : parse().id || (unsaved() || spotOf(p.id, rows) >= 0 ? p.id : 0);
      if (!want && rows.length) {                      // 刚打开、什么都没筛：先看她开了口的那一条。筛过、翻过页：从头一条看起
        want = (!filtered() && p.page === 1 && rows.filter(function (r) { return r.reply; })[0] || rows[0]).id;
      }
      p.id = want;
      putList(res);
      news(0);
      if (land === "top" || land === "end") setHash(want ? "#patrol/" + want : "#patrol");
      if (!want) { p.sig = ""; p.live = false; p.item = null; latest("detail"); fill(slot("patrol-detail"), emptyBox("这里没有可以看的记录")); return null; }
      if (again !== true && again !== want && p.item && p.item.id === want) { latest("detail"); recrumb(); reveal(list); return null; }
      return pick(want, land === "top" || land === "end");
    }, function (e) {
      if (mine()) p.land = "";
      throw e;
    });
  }
  function spotOf(id, rows) { return (rows || S.patrol.items).map(function (r) { return r.id; }).indexOf(id); }   // 排在这一页的第几条，不在是 -1
  function unsaved() { return !!(S.patrol.id && DRAFTS[draftKey(S.patrol.id)]); }   // 眼前这一条有没有没保存的改动
  // 换了筛选、翻了页，就不再钉着原来那一条。它有没保存的改动的话接着开着，免得写到一半被换走
  function unpin() {
    if (unsaved()) return;
    S.patrol.id = 0;
    if (parse().id) setHash("#patrol");
  }
  // asked：人点名要看的这一条（点了那一行，按了 J、K）；不是的话，就是列表换了以后顺手挑的
  function pick(id, asked) {
    var p = S.patrol, mine = latest("detail"), list = slot("patrol-list"), fresh = !p.item || p.item.id !== id;
    p.id = id;
    $$(".sb-row", list).forEach(function (li) { li.classList.toggle("is-selected", Number(li.getAttribute("data-id")) === id); });
    if (asked && list.contains(document.activeElement)) refocus(list, ".is-selected .sb-row-hit", true);   // 焦点在列表里，就跟着选中的那一行走
    reveal(list, asked);
    return call("review", { action: "detail", group: roomId(), id: id }).then(function (res) {
      if (!mine()) return;
      drawDetail(res.item);
      SB.refresh(slot("patrol-detail"));
      if (fresh) face(asked);
    }, function (e) {                                  // 这一条读不到（多半是过期清掉了）：只说在右边，左边的列表照旧
      if (!mine()) return;
      p.sig = ""; p.live = false; p.item = null;
      fill(slot("patrol-detail"), emptyBox("这一条读不到", e.message));
    });
  }
  /* 换了一条，就从头看起：详情的开头要是已经滚到屏幕上面去了，把它滚回来。
     窄屏上列表在上、详情在下，人点名要看的那一条还在屏幕底下的话，也滚过去 */
  function face(asked) {
    var top = slot("patrol-detail").getBoundingClientRect().top;
    if (top < 0 || (asked && top > window.innerHeight * 0.6)) window.scrollBy({ top: top - 12, behavior: SB.calm() || top < 0 ? "auto" : "smooth" });
  }
  // rows 是新的在前。找离 x 最近的一条：by 是 1 往早里找，是 -1 往晚里找
  function beyond(rows, x, by) {
    var fit = rows.filter(function (r) { return r.id !== x.id && (r.at < x.at || (r.at === x.at && r.id < x.id)) === by > 0; });
    return fit[by > 0 ? 0 : fit.length - 1] || null;
  }
  // 往下（by 是 1）、往上（by 是 -1）的那一条。眼前这一条不在这一页里的话（换过筛选、刚保存完），按时间接着找
  function nextTo(by) {
    var p = S.patrol, i = spotOf(p.id);
    return i >= 0 ? p.items[i + by] : p.item ? beyond(p.items, p.item, by) : p.items[0];
  }
  function canTurn(by) { return by > 0 ? S.patrol.page < S.patrol.pages : S.patrol.page > 1; }
  function step(by) {                                  // 下一条、上一条。走到一页的头尾，接着翻页
    var p = S.patrol, next = nextTo(by);
    if (viewOf() !== p.view) return;                   // 新的一页还没摆上来，等它
    if (next) { jump("#patrol/" + next.id); return; }
    if (!canTurn(by)) return;
    p.land = by > 0 ? "top" : "end";
    turn(p.page + by);
  }
  function turn(to) {                                  // 翻到第几页。写的不是数就不动，超出头尾的停在头一页、最后一页
    var p = S.patrol, page = Math.trunc(Number(to));
    page = String(to).trim() === "" || !isFinite(page) ? p.page : Math.max(1, Math.min(p.pages, page));
    slot("patrol-page").value = page;
    if (page === p.page) return Promise.resolve();
    p.page = page;
    if (!p.land) unpin();
    return redraw("patrol", loadList);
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
  /* 「这一句」里挂在两个气泡底下的小字，不用往下翻就看得出：接的是谁的哪一段，为什么没发，记下的模型名从哪来，草稿花了多少。
     记录上没有的那一项就不写 */
  function footnote(head, kids) { return el("span.sb-msg-note", null, [el("b", { text: head }), kids]); }
  function askedNotes(d) {                             // 群友那句底下
    var thread = threadOf(d), previous = d.previous, silent = d.kind === "silent";
    if (!thread) return null;
    var notes = [footnote(silent ? "像是接话" : "接着聊", thread.brief + "。" + thread.by)];
    if (previous && previous.reply) {
      var line = previous.reply.replace(/\s+/g, " ");
      var excerpt = Array.from(line);
      if (excerpt.length > 80) line = excerpt.slice(0, 80).join("") + "…";
      notes.push(footnote(silent ? "候选原话" : "接的原话", ["小绘对", who(previous.nickname), "说过「", say(line), "」"]));
    }
    return notes;
  }
  function reviewAnswer(d, live, steps) {              // 她那一句，或者没发出去的草稿
    var label = "小绘", body = d.reply, dec = d.decision || {}, trace = d.trace || {}, how = WROTE[dec["起草状态"]], from = FROM[dec["模型依据"]], used = [];
    if (d.stage === "已合并") {
      return el("div.sb-msg.is-hers", null, [
        el("b.sb-msg-who", { text: "小绘 · 同题合答" }),
        el("p", null, say(d.merged ? d.merged.reply || "合答进度 · " + d.merged.stage : "合答记录已不可用。")),
        d.merged ? footnote("一起问的", [who(d.merged.nickname), say(d.merged.text)]) : null
      ]);
    }
    if (!body && showDraft(d)) {
      if (d.draft) {
        label += " · " + (how && how[1] || "没有发出的草稿");
        body = d.draft;
      } else if (dec["起草状态"] === "未收到正文") {
        body = "请求发出去了，还没收到正文就停下了。";
      } else if (d.stage === "已撤销") {
        body = trace.requests || d.model ? "这次起草没有留下正文。" : "还没动笔就停下了，没有调用起草模型。";
      }
      if (trace.requests) used.push("起草 " + (trace.requests.tokens ? comma(trace.requests.tokens) + " 弦能" : "没有报上来"));
      if (trace.recheck) used.push("复核 " + (trace.recheck.tokens ? comma(trace.recheck.tokens) + " 弦能" : "没有报上来"));
    }
    if (!body) body = live ? "还没有发出，这一句还在路上。" : lostOf(d) ? "这一句没有发出来，记录断在了半路。" : "这一句她没有开口。";
    return el("div.sb-msg.is-hers" + (d.reply ? "" : ".is-none"), null, [
      el("b.sb-msg-who", { text: label }), el("p", null, say(body)),
      d.reply || live ? null : footnote("为什么", say(steps[steps.length - 1].sum)),   // 和回路最后一环说的是同一句
      d.model ? footnote("模型", [idOf(d.model), from ? state(from[0], from[1]) : null]) : null,
      used.length ? footnote("用量", used.join("，")) : null
    ]);
  }
  function crumbOf(d) {                               // 详情最上面那一行：第几条、什么时候、复盘到哪一步、上一条下一条
    var p = S.patrol, i = spotOf(d.id), st = statusOf(d);
    function go(by, sign, name, key) {
      return el("button", { type: "button", "aria-label": name, title: name + "（" + key + "）", disabled: !nextTo(by) && !canTurn(by), on: { click: function () { step(by); } } }, sign);
    }
    return el("div.sb-crumb", null, [
      el("b", { text: i >= 0 ? "第 " + comma((p.page - 1) * p.size + i + 1) + " 条" : DRAFTS[draftKey(d.id)] ? "还没保存的一条" : "单独打开的一条" }),
      el("span", { text: i >= 0 ? (filtered() ? "筛出 " : "共 ") + comma(p.total) + " 条" : "不在左边这一页里" }),
      el("time", { text: monthDay(d.at) + " " + clock(d.at, true) }),
      state(STATUS[st][0], STATUS[st][1]),
      el("div.sb-crumb-end", null, el("div.sb-pager", null, [go(-1, "‹", "上一条", "K"), go(1, "›", "下一条", "J")]))
    ]);
  }
  function recrumb() {                                 // 列表换了：只换这一行，下面正写着的表单不动
    var p = S.patrol, old = $(".sb-crumb", slot("patrol-detail")), fresh, had;
    if (!old || !p.item) return;
    fresh = crumbOf(p.item);
    if (fresh.outerHTML === old.outerHTML) return;
    had = old.contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") : "";
    old.parentNode.replaceChild(fresh, old);
    if (had && !refocus(fresh, 'button[aria-label="' + had + '"]:not([disabled])', true)) refocus(fresh, "button:not([disabled])", true);
  }
  function drawDetail(d) {
    var p = S.patrol, box = slot("patrol-detail");
    var had = $(".sb-crumb", box) && $(".sb-crumb", box).contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") : "";
    learn([d.nickname].concat(d.context.map(function (c) { return c.nickname; })));
    p.item = d;
    var steps = pathOf(d);
    var fig = routeOf(d, steps), flow = flowOf(steps), live = nowOf(d), spoke = !!(d.reply || d.draft);
    var replayBtn = el("button.sb-btn.is-sm", { type: "button", on: { click: function () { replay(fig, flow, replayBtn); } } }, el("span", { text: "回放" }));
    var saved = el("span.pg-saved", { role: "status", text: p.saved === d.id ? "已保存" : "" });
    var submit = el("button.sb-btn.is-primary", { type: "submit" }, el("span", { text: "保存反馈" }));
    var key = draftKey(d.id), kept = DRAFTS[key], told = false, saving = false;
    var base = { ds: d.decision_score || 0, rs: spoke ? d.reply_score || 0 : 0, preferred: d.preferred || "", note: d.note || "", approved: !!d.approved };
    function same(v) { return Object.keys(base).every(function (k) { return v[k] === base[k]; }); }
    p.saved = 0;
    if (p.lost && p.lost.id === d.id) p.lost = null;   // 回来看它了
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
      if (saving) return;                              // 连点两下会撞上「记录已有变化」
      var at = form.contains(document.activeElement) ? document.activeElement : null;   // 保存后整块重画，记住焦点原来在哪
      var back = !at ? "" : at.type === "radio" ? '[name="' + at.name + '"]:checked' : at.type === "checkbox" ? '[name="' + at.name + '"]' : 'button[type="submit"]';
      // 在打字的框里按 Ctrl+Enter 存的，焦点当场就放到「保存反馈」上：不等存完，接着按 J 就是看下一条，不会往框里打字
      if (/^(TEXTAREA|INPUT)$/.test(at && at.tagName) && !/^(radio|checkbox)$/.test(at.type)) submit.focus({ preventScroll: true });
      saving = true;
      if (p.lost && p.lost.id === d.id) p.lost = null;   // 上一回没存上，这一回还不知道
      dirty("正在保存");
      call("review", {
        action: "save", group: roomId(), id: d.id, revision: d.revision,
        decision_score: Number(form.elements.ds.value), reply_score: form.elements.rs ? Number(form.elements.rs.value) : 0,
        preferred: form.elements.preferred.value.trim(), note: form.elements.note.value.trim(), approved: form.elements.approved.checked
      }).then(function () {
        delete DRAFTS[key];
        push(key, true);
        if (p.id === d.id) {                           // 还看着这一条。筛着「待复盘」的话，它已经不在列表里了，也接着看它，按 J 再走
          p.saved = d.id;
          p.land = "stay";
        }                                              // 存着的时候已经按了 J：只换左边的列表，不碰正看着的那一条
        return redraw("patrol", function () { return loadList(d.id); }).then(function () {
          var on = document.activeElement;
          if (back && p.id === d.id && (!on || on === document.body)) refocus(slot("patrol-detail"), "form.sb-form " + back);   // 存着的时候已经去点了别处，就不抢回来
        });
      }, function (e) {
        saving = false;
        dirty(e.message, true);
        p.lost = { id: d.id, text: clock(d.at, true) + " 那一条：" + String(e.message).replace(/[。.]$/, "") + "。改动还替你留着，" };
        tellLost();
      });
    });

    fill(box, [
      crumbOf(d),
      sec("这一句", "Message", null, el("div.sb-talk", null, [
        el("div.sb-msg", null, [
          el("b.sb-msg-who.sb-name", { text: d.nickname }),
          d.quote ? el("span.sb-msg-quote", null, say(d.quote)) : null,
          el("p", null, say(d.text)),
          d.caption ? el("span.sb-msg-seen", null, ["影像所见：", say(d.caption)]) : null,
          askedNotes(d)
        ]),
        reviewAnswer(d, live, steps)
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
    if (had && !refocus(box, '.sb-crumb button[aria-label="' + had + '"]:not([disabled])', true)) refocus(box, ".sb-crumb button:not([disabled])", true);
  }
  function remove(d) {
    ask({ title: "删除这条记录？", text: "删除后不能恢复。如果它已经批准，导出里也不会再有这一条。", yes: "删除" }).then(function (yes) {
      if (!yes) return;
      call("review", { action: "delete", group: roomId(), id: d.id, revision: d.revision }).then(function () {
        var p = S.patrol, i = p.items.map(function (r) { return r.id; }).indexOf(d.id);
        delete DRAFTS[draftKey(d.id)];
        push(draftKey(d.id), true);
        p.land = i < 0 ? "" : i;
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
  function showRows(r) {                               // 从评分对比的一行，跳到它对应的那几条记录
    Object.assign(S.patrol, { tab: "records", kind: r.kind, model: r.model || "__none", mode: "", status: "reviewed", q: "", page: 1, id: 0 });
    if (parse().id) setHash("#patrol");
    redraw("patrol");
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
      var cols = ["复盘过", "该不该开口", "说得怎么样", "已批准"];
      function num(i, kids) { return el("td.is-num.pg-nowrap", { "data-th": cols[i] }, kids); }   // 手机上一行摊成一张卡，列名写在数字上面
      fill(slot("patrol-compare"), [
        el("thead", null, el("tr", null, ["类型", "回复模型", "提示词版本"].map(function (h) { return el("th", { text: h }); })
          .concat(cols.map(function (h) { return el("th.is-num", { text: h }); })))),
        el("tbody", null, res.items.map(function (r) {
          return el("tr", null, [el("td.pg-nowrap", { text: KIND[r.kind] || r.kind }), el("td.pg-id", null, r.model ? idOf(r.model) : "未记录"), el("td.pg-variant", { text: r.variant || "—" }),
            num(0, el("button.sb-link", { type: "button", title: "去「逐条记录」看这个类型、这个模型复盘过的记录。提示词版本筛不了，会一起列出来", on: { click: function () { showRows(r); } } }, comma(r.n) + " 条")),
            num(1, mark(r.decision, r.dn)), num(2, r.kind === "idle" && !r.rn ? "不适用" : mark(r.response, r.rn)), num(3, comma(r.approved))]);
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
  function chipsSig() {
    var m = room().memory || {}, q = room().digest || {};
    return [roomId(), S.boot.memory_on, m.members, m.profiles, m.digests, m.glossary, q.last_success, q.error_at, q.held].join("|");
  }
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
    if (c.tab === "experiences" || c.tab === "held") return drawArchive(c.tab);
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
    function of() { var kinds = arguments; return facts.filter(function (f) { return !paused(f) && Array.prototype.indexOf.call(kinds, f.kind) >= 0; }); }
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
        field("archive", "综合档案", "Data archive", ["发言 " + comma(m.msg_count) + " · 记了 " + facts.length + " 条 · " + monthDay(m.updated_at) + " 更新"].concat(m.aliases && m.aliases.length ? ["曾用名 " + m.aliases.join("、")] : []), "")
      ])
    ]);
    var table = facts.length ? el("div.pg-records", null, facts.map(function (f, at) {
      var kept = f.kind === "base", duration = kept ? "长期" : f.hits + " 次印证 · " + leftOf(f.expires_at);
      return el("article.pg-record", null, [
        el("div.pg-source", null, [state(paused(f) ? "wait" : "on", sourceOf(f)), FACT[f.kind] || f.kind, duration, f.at ? when(f.at) : ""]),
        el("b", null, say(f.note)),
        f.evidence ? el("blockquote", null, [f.speaker ? who(f.speaker) : "原话", "　", say(f.evidence)]) : null,
        el("div.pg-line-actions", null, [
          f.source && actionLink(paused(f) ? "核对印象" : "纠正", function () { correct(m, f); }),
          f.source && !f.excluded && actionLink(f.hidden ? "解除暂停" : "暂停使用", function () {
            changeMemory({ action: "fact", member: m.id, fact: f.id, op: f.hidden ? "restore" : "hide" });
          }),
          actionLink("忘掉", function () { forget(m, f, at); }, true)
        ])
      ]);
    })) : emptyBox("还没有这位引航者的印象", "发言还不够多，或者说的都是不用记的话。");
    var recent = el("div.sb-list");
    var head = el("section.sb-sec", { style: "--sb-wobble:1" }, [
      el("div.sb-sec-head", null, [el("h2", { text: "记忆芯片" }), el("i.sb-en", { text: "Memory chip" }), el("span.sb-sec-rule"), el("span.sb-sec-aside", { text: "发言第 " + rank + " · 共 " + comma(total) + " 位" })]),
      chip
    ]);
    fill(slot("chips-detail"), [
      head,
      sec("每一条印象", "Notes", "来源与原话", table),
      sec("最近和这位有关的几句", "Recent", null, recent)
    ]);
    return call("review", { action: "list", group: roomId(), q: m.nickname, size: 3 }).then(function (res) {
      if (!mine()) return;
      if (res.items.length) listOf(recent, res.items, null, 0);
      else fill(recent, emptyBox("记录里还没有这位的话"));
    }, function (e) { if (mine()) fill(recent, emptyBox("这几句没有读到", e.message)); });
  }
  function actionLink(label, click, danger) {
    return el("button.sb-link" + (danger ? ".is-danger" : ""), { type: "button", text: label, on: { click: click } });
  }
  function paused(item) { return item.hidden || item.excluded || ["legacy", "retold", "inference"].indexOf(item.source) >= 0; }
  function sourceOf(f) {
    var source = { self: "本人自述", manual: "人工确认", legacy: "旧档待核", inference: "推测待核", retold: "转述待核", joke: "群聊玩笑" };
    return (source[f.source] || "已有印象") + (f.excluded ? " · 排除词" : f.hidden ? " · 已暂停" : "");
  }
  function changeMemory(body) {
    var group = roomId();
    body.group = group;
    return call("memory", body).then(function () {
      if (roomId() !== group) return;
      if (body.section === "held" || body.section === "backlog") { boot(true); return; }
      return redraw("chips");
    }, function (e) { return sorry("没有保存", e).then(function () { redraw("chips"); }); });
  }
  function correct(m, f) {
    var input = el("input.sb-input", { type: "text", maxlength: 140, value: f.note, required: true });
    ask({ title: "核对这条印象", yes: "确认使用", body: el("label.pg-edit", null, [who(m.nickname), input]),
      text: f.evidence ? ["原话　", say(f.evidence)] : "这条缺少可以回查的原话。确认后会标为人工确认。"
    }).then(function (yes) {
      if (yes) return changeMemory({ action: "fact", member: m.id, fact: f.id, op: "confirm", note: input.value.trim() });
    });
  }
  function forget(m, f, at) {                         // at：这一条在表里排第几
    ask({ title: "让她忘掉这一条？", text: ["「", say(f.note), "」忘掉以后，她回答时不会再用到。群里以后再提起，她可能重新记下。"], yes: "忘掉" }).then(function (yes) {
      if (!yes) return;
      call("memory", { action: "forget", group: roomId(), member: m.id, fact: f.id }).then(function () {
        redraw("chips").then(function () {             // 按过的那个按钮没了：焦点给补到这个位置上的一条，一条不剩就回到左边这位
          var left = $$(".pg-record .is-danger", slot("chips-detail"));
          if (left.length) left[Math.min(at, left.length - 1)].focus(); else refocus(slot("chips-list"), ".is-selected");
        });
      }, function (e) {
        sorry("没有忘掉", e).then(function () { redraw("chips"); });
      });
    });
  }
  function drawQueue() {
    var q = room().digest, box = slot("chips-queue");
    slot("chips-pending").hidden = !q || !q.pending;
    if (!q || !q.batch) { box.hidden = true; return; }
    box.hidden = false;
    var left = q.retry_at - nowTs(), busy = q.running, waiting = left > 0 && !busy;
    var status = busy ? "正在整理" : waiting ? wait(left) + " 后重试" : q.pending >= q.batch ? "等待整理" : q.pending ? "等下一批" : "已整理完";
    var run = el("button.sb-btn.is-primary", { type: "button", disabled: !q.pending || busy, on: { click: function () {
      var group = roomId();
      run.disabled = true;
      call("panel", { action: "summarize", group: group }).then(function () {
        if (group === roomId()) { q.running = true; drawQueue(); plan(1100); }
      }, function (e) { run.disabled = false; sorry("没有启动整理", e); });
    } } }, el("span", { text: busy ? "正在整理" : "立即整理" }));
    fill(box, sec("整理进度", "Queue", state(waiting ? "wait" : "on", status), [
      el("div.pg-queue", null, [kv([
        { k: "待整理", v: comma(q.pending) + " 条", small: "每 " + q.batch + " 条自动整理" },
        { k: "最早积压", v: q.oldest ? when(q.oldest) : "无" },
        { k: "隔离区", v: comma(q.held) + " 条" }
      ]), kv([
        { k: "上次成功", v: q.last_success ? when(q.last_success) : "还没有" },
        { k: "上次失败", v: q.last_error || "无", small: q.error_at ? when(q.error_at) : "", fault: q.failures > 0 },
        { k: "连续失败", v: comma(q.failures) + " 次", small: waiting ? "预计 " + clock(q.retry_at, true) + " 重试" : "" }
      ])]),
      el("div.pg-line-actions", null, [run, q.held > 0 && actionLink("查看隔离消息", function () { S.chips.tab = "held"; redraw("chips"); }),
        el("span.sb-note", { text: "手动整理会把剩余消息一并交给摘要模型。" })])
    ]));
  }
  function archiveActions(section, row) {
    if (!row.id) return null;
    var held = section === "held", op = row.hidden ? "restore" : "hide";
    function change(kind) { return changeMemory({ action: "change", section: section, id: row.id, op: kind }); }
    if (section === "backlog") {
      return actionLink("移入隔离区", function () { change("hold"); });
    }
    return el("div.pg-line-actions", null, [
      row.excluded ? state("wait", "命中群记忆排除词") : actionLink(held ? "移回待整理" : row.hidden ? "恢复使用" : "暂停使用", function () { change(op); }),
      actionLink("删除", function () {
        ask({ title: "删除这条记录？", text: say(row.text || row.digest_text), yes: "删除" }).then(function (yes) { if (yes) change("delete"); });
      }, true)
    ]);
  }
  function drawArchive(tab) {
    var mine = latest(tab), c = S.chips, group = roomId(), held = tab === "held", pending = tab === "backlog";
    return Promise.all([call("memory", { action: tab, group: group, page: c[tab], size: 8 }), names()]).then(function (all) {
      if (!mine() || (pending ? "digests" : tab) !== c.tab || group !== roomId()) return;
      var res = all[0], pages = Math.max(1, Math.ceil(res.total / 8)), box = slot("chips-" + tab);
      if (c[tab] > pages) { c[tab] = pages; return drawArchive(tab); }
      if (!res.total && pending) { fill(box, emptyBox("这一批已经处理完")); return; }
      if (!res.total) { fill(box, emptyBox(held ? "没有隔离消息" : "还没有共同经历", held ? "整理时单独被拦的消息会留在这里。" : "两位以上群友提到同一件事，核对过原话后才会记下来。")); return; }
      var records = el("div.pg-records", null, res.items.map(function (r) {
        var reason = pending ? "待整理" : held ? r.reason : paused(r) ? "已暂停" : "使用中";
        return el("article.pg-record", null, [
          el("div.pg-source", null, [state(held || paused(r) ? "wait" : "on", reason), when(r.at), r.nickname ? who(r.nickname) : ""]),
          el("p", null, say(r.text)), (r.evidence || []).map(function (m) {
            return el("blockquote", null, [who(m.nickname), " · " + when(m.at) + "　", say(m.text)]);
          }), tab === "experiences" && !r.evidence.length ? el("p.sb-note", { text: "原话已超出本地保留范围。" }) : null,
          archiveActions(tab, r)
        ]);
      }));
      var row = el("div.sb-pager-row");
      pager(row, "共 " + comma(res.total) + " 条", c[tab], pages, function (to) { c[tab] = to; redraw("chips", function () { return drawArchive(tab); }); });
      fill(box, [records, row]);
    });
  }
  function drawDigests() {
    drawQueue();
    if (slot("chips-pending").open) return Promise.all([drawArchive("backlog"), digestList()]);
    return digestList();
  }
  function digestList() {
    var c = S.chips, mine = latest("digests");
    return Promise.all([call("memory", { action: "digests", group: roomId(), page: c.dpage, size: 5 }), names()]).then(function (all) {
      var res = all[0];
      if (!mine()) return null;
      var pages = Math.max(1, Math.ceil(res.total / 5)), box = slot("chips-digests");
      if (c.dpage > pages) { c.dpage = pages; return drawDigests(); }
      box.hidden = !res.items.length;
      fill(box, res.items.map(function (d, i) {
        var newest = c.dpage === 1 && !i && !paused(d);
        return el("li" + (newest ? ".is-now" : ""), null, [
          el("div.sb-flow-head", null, [el("b", { text: when(d.created_at) }), el("span.sb-flow-sum", { text: paused(d) ? "已暂停" : newest ? "最新的一段" : "" }), el("span.sb-flow-meta", { text: "整理了 " + d.msg_count + " 句" })]),
          el("div.sb-flow-body", null, [el("p", null, say(d.digest_text)), archiveActions("digests", d)])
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

  roomBtn.addEventListener("click", function () { if (menuBtn === roomBtn) closeMenu(); else openMenu(); });
  slot("patrol-model").addEventListener("click", function () { if (menuBtn === this) closeMenu(); else openModels(); });
  slot("patrol-model").addEventListener("keydown", function (ev) {   // 和下拉框一样，按上下键也点得开
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault(); if (menuBtn !== this) openModels(); }
  });
  menu.addEventListener("click", function (ev) {
    var b = ev.target.closest ? ev.target.closest("button[data-room], button[data-model]") : null;
    if (!b) return;
    closeMenu(true);
    if (b.hasAttribute("data-room")) setRoom(Number(b.getAttribute("data-room")));
    else setModel(b.getAttribute("data-model"));
  });
  menu.addEventListener("keydown", function (ev) {
    var all = $$("button", menu), i = all.indexOf(document.activeElement), to = -1;
    if (ev.key === "ArrowDown") to = (i + 1) % all.length;
    else if (ev.key === "ArrowUp") to = (i - 1 + all.length) % all.length;
    else if (ev.key === "Home") to = 0;
    else if (ev.key === "End") to = all.length - 1;
    else if (ev.key === "Tab") closeMenu(true);        // 焦点先回到按钮上，再由浏览器挪到下一个，菜单不留在身后
    if (to >= 0 && all[to]) { ev.preventDefault(); all[to].focus(); }
  });
  document.addEventListener("click", function (ev) { if (menuBtn && !menu.contains(ev.target) && !menuBtn.contains(ev.target)) closeMenu(); });
  window.addEventListener("resize", function () { closeMenu(); });
  window.addEventListener("scroll", function (ev) { if (ev.target !== menu && !menu.contains(ev.target)) closeMenu(); }, true);   // 菜单自己滚不算

  document.getElementById("mask").addEventListener("change", function () { app.classList.toggle("is-masked", this.checked); });
  reloadBtn.addEventListener("click", function () { boot(true); });

  app.addEventListener("click", function (ev) {
    var b = ev.target.closest ? ev.target.closest("[data-tabs] button, [data-act]") : null;
    if (!b) return;
    var act = b.getAttribute("data-act");
    function toTop() { slot("patrol-scroll").scrollTop = 0; refocus(slot("patrol-list"), ".sb-row-hit", true); }   // 原来按的那个按钮没了，焦点放到头一行
    if (act === "export") { exportAll(); return; }
    if (act === "boot") { boot(); return; }
    if (act === "clear") { clearFilters().then(toTop); return; }
    if (act === "next") { turn(S.patrol.page + 1).then(toTop); return; }
    if (act === "news") {                              // 把新记录换上来：回到第一页，筛选不动，看着的那一条也不动
      S.patrol.page = 1;
      redraw("patrol", loadList).then(toTop);
      return;
    }
    var name = b.parentElement.getAttribute("data-tabs");
    if (!name) return;
    S[name].tab = b.getAttribute("data-tab");
    redraw(name);
  });
  // 页码：回车或者点「跳转」才翻。翻完焦点还在框里、数字选着，可以接着打下一个；打了没跳就走开的，变回现在这一页
  slot("patrol-page").addEventListener("focus", function () { this.select(); });
  slot("patrol-page").addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") { ev.preventDefault(); ev.stopPropagation(); turn(this.value); this.select(); }
    if (ev.key === "Escape") { this.value = S.patrol.page; this.select(); }
  });
  slot("patrol-page").addEventListener("blur", function () {
    var input = this;                                  // 晚一点再变：有的浏览器点按钮时不说焦点去了哪，得等「跳转」先读到这个数
    setTimeout(function () { if (document.activeElement !== input) input.value = S.patrol.page; }, 600);
  });
  slot("patrol-prev").addEventListener("click", function () { turn(S.patrol.page - 1); });
  slot("patrol-next").addEventListener("click", function () { turn(S.patrol.page + 1); });
  slot("patrol-go").addEventListener("click", function () { turn(slot("patrol-page").value); });
  slot("patrol-size").addEventListener("change", function () {   // 换了每页几条：停在正看着的那一条所在的页；它不在这一页里，就停在这一页原来的头一条
    var p = S.patrol, spot = (p.page - 1) * p.size + Math.max(0, spotOf(p.id));
    p.size = Number(this.value);
    p.page = Math.floor(spot / p.size) + 1;
    redraw("patrol", loadList);
  });
  ["status", "mode"].forEach(function (key) {
    slot("patrol-" + key).addEventListener("change", function () { S.patrol[key] = this.value; refilter(); });
  });
  slot("patrol-reset").addEventListener("click", clearFilters);
  typed("patrol-q", function (v) { S.patrol.q = v; refilter(); });
  slot("chips-pending").addEventListener("toggle", function () {
    if (this.open) redraw("chips", function () { return drawArchive("backlog"); });
  });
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
    if (S.page !== "patrol" || S.patrol.tab !== "records" || dlg.open || !menu.hidden) return;
    // 在能打字的地方按 J、K 是打字。单选、勾选和页码框打不进字母，照样当成下一条、上一条
    var typing = /^(TEXTAREA|SELECT)$/.test(ev.target.tagName || "") || (ev.target.tagName === "INPUT" && !/^(radio|checkbox|number)$/.test(ev.target.type));
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter") {
      var form = $("form.sb-form", slot("patrol-detail"));
      if (form) { ev.preventDefault(); form.requestSubmit ? form.requestSubmit() : form.dispatchEvent(new Event("submit", { cancelable: true })); }
      return;
    }
    if (typing || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    if (!/^[jk]$/i.test(ev.key)) return;
    ev.preventDefault();                               // 在页码框里按，别把选着的数字顶掉
    step(/j/i.test(ev.key) ? 1 : -1);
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
    if (S.page === "chips" && S.chips.tab === "digests") return !!(room().digest || {}).running;
    return S.page === "home" ? S.home.live : S.page === "patrol" ? S.patrol.live || S.patrol.items.some(nowOf) : false;
  }
  function held() {                                   // 现在为什么不读。null 是可以读；空字符串是等一下就好，不用说
    var sel = window.getSelection ? window.getSelection() : null, name;
    if (document.documentElement.hasAttribute("data-still")) return "这一页设成了不自己刷新";
    if (dlg.open) return "开着确认框";
    if (!menu.hidden) return "开着一张菜单";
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
        if (res.total !== p.total) putList(res);
        else { p.items = res.items; res.items.forEach(swapRow); drawPager(); }
        news(0);
      } else if (top && added.length && added.every(function (r) { return r.at > top.at || (r.at === top.at && r.id > top.id); })) {
        // 多出来的都比眼前最新的一条还新：是新记录把这一页往下挤了。不替人挪，只说一声；还在的那几行，变了的照样换
        p.items = p.items.map(function (r) { return res.items.filter(function (x) { return x.id === r.id; })[0] || r; });
        p.items.forEach(swapRow);
        news(added.length < res.items.length ? added.length : -1);
      } else {                                         // 少了几条（在别处删了、过期了），或者原来是空的：照新的摆
        putList(res);
        news(0);
        if (!p.id && res.items.length) return pick((res.items.filter(function (r) { return r.reply; })[0] || res.items[0]).id);
      }
      recrumb();                                       // 眼前这一条排第几，可能跟着变了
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
      var open = $$("details", box).map(function (d) { return d.open; }), at = spotOf(id);   // 哪几环展开着，换完照旧
      drawDetail(res.item);
      if (at >= 0) { p.items[at] = res.item; swapRow(res.item); }   // 被新记录挤出这一页的，上面没换到它那一行
      $$("details", box).forEach(function (d, i) { if (i < open.length) d.open = open[i]; });
      SB.refresh(box);
    }, function () {});                                // 这一条读不到了：先不动，等人自己点
  }
  function softChips() {
    var box = slot("chips-detail"), at;
    if (S.chips.tab === "digests" && !memoryShut()) drawQueue();
    if (chipsSig() === S.chips.sig) return null;
    at = $$(".pg-record button", box).indexOf(document.activeElement);
    return quietly("chips", renderChips).then(function () {
      var left = $$(".pg-record button", box);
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
        oops(S.page, "没读到", "这次刷新没有成功：" + text + "。下面还是上一次读到的内容。");
        return;
      }
      fill(box, [emptyBox("没有连上星空板", text + "。"), el("div.pg-boot-again", null, el("button.sb-btn", { type: "button", "data-act": "boot" }, el("span", { text: "再试一次" })))]);
      lift();
    });
  }
  boot();
})();
