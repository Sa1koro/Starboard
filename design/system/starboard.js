/* 星空板设计系统 · 脚本
   不依赖任何库，用一个 script 标签引入就行。管这几件事：
   1. 房间外观：<html data-look="paper|lobby|tablet">，选了哪套记在这台浏览器里。
      不叫 data-theme，是因为 AstrBot 会把面板页面根上的 data-theme 改写成 light / dark
   2. 宽体数字：<span class="sb-num" data-digits>412</span> 画成线条，不需要字体文件
   3. 弦能回路：给 <figure class="sb-route"> 按当前主题画连线和节点；Starboard.replay() 把一条回路从头走一遍
   4. 星图：给 <div class="sb-map"> 排位置、画连线
   5. 评分：<fieldset class="sb-score"> 选到几就点亮几颗
   页面内容变了以后调一次 Starboard.refresh()。
   这里只管形状和位置，颜色全在 theme-*.css 里。 */
(function () {
  "use strict";

  var LOOKS = ["paper", "lobby", "tablet"];
  var KEY = "starboard.look";
  var html = document.documentElement;
  var STAR = "M0-10C1.2-3.5 3.5-1.2 10 0 3.5 1.2 1.2 3.5 0 10-1.2 3.5-3.5 1.2-10 0-3.5-1.2-1.2-3.5 0-10Z";

  function r1(v) { return Math.round(v * 10) / 10; }
  function r2(v) { return Math.round(v * 100) / 100; }
  function each(list, fn) { Array.prototype.forEach.call(list, fn); }

  /* ── 1. 房间外观 ── */
  function look() {
    var v = html.getAttribute("data-look");
    return LOOKS.indexOf(v) < 0 ? LOOKS[0] : v;
  }
  function setLook(name) {
    if (LOOKS.indexOf(name) < 0) name = LOOKS[0];
    html.setAttribute("data-look", name);
    try { localStorage.setItem(KEY, name); } catch (e) { /* 存不了就只管这一次 */ }
    syncLooks();
    refresh();
    // 面板嵌在沙盒里存不了本地，页面可以听这个事件，把选择记到别处
    try { document.dispatchEvent(new CustomEvent("starboard:look", { detail: name })); } catch (e) { /* 老浏览器没有 CustomEvent 构造器 */ }
  }
  function syncLooks() {
    var now = look();
    each(document.querySelectorAll("[data-set-look]"), function (b) {
      var on = b.getAttribute("data-set-look") === now;
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-checked", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;   // 一组只占一个 Tab 位，组内用方向键换
    });
  }

  /* ── 2. 宽体数字：按七段的走法画线，圆角靠 stroke-linejoin ── */
  var GLYPH = {
    "0": [["M0 0H10V14H0Z"], ["M2.9 10.4 7.1 3.6", 0.62]],
    "1": [["M1.5 0H5.5V14"]],
    "2": [["M0 0H10V7H0V14H10"]],
    "3": [["M0 0H10V14H0"], ["M3.5 7H10"]],
    "4": [["M0 0V7H10"], ["M10 0V14"]],
    "5": [["M10 0H0V7H10V14H0"]],
    "6": [["M10 0H0V14H10V7H0"]],
    "7": [["M0 0H10V14"]],
    "8": [["M0 0H10V14H0Z"], ["M0 7H10"]],
    "9": [["M10 7H0V0H10V14H0"]],
    "N": [["M0 14V0L10 14V0"]],
    "O": [["M0 0H10V14H0Z"]],
    "K": [["M0 0V14"], ["M10 0 1.5 7 10 14"]],
    "S": [["M10 0H0V7H10V14H0"]],
    "/": [["M1 14 9 0"]],
    "-": [["M2 7H8"]],
    "+": [["M1.5 7H8.5"], ["M5 3.5V10.5"]]
  };
  var NARROW = { "1": 7, ".": 3, ",": 3, ":": 3, " ": 5 };

  function dot(x, y, s) {
    return '<rect x="' + r2(x) + '" y="' + r2(y) + '" width="' + r2(s) + '" height="' + r2(s) + '"/>';
  }
  function drawNum(el) {
    var text = el.getAttribute("data-digits");
    if (!text) {
      text = (el.textContent || "").trim();
      el.setAttribute("data-digits", text);
    }
    var up = text.toUpperCase(), i, k, ch, g;
    for (i = 0; i < up.length; i++) {
      ch = up.charAt(i);
      if (!GLYPH[ch] && !NARROW[ch]) {      // 有画不了的字，就老老实实写成文字
        el.textContent = text;
        el.classList.add("is-plain");
        el.removeAttribute("role");
        el.removeAttribute("aria-label");
        return;
      }
    }
    var sw = parseFloat(getComputedStyle(el).getPropertyValue("--sb-dw")) || 2.2;
    var gap = 3.4, x = sw / 2, out = "";
    for (i = 0; i < up.length; i++) {
      ch = up.charAt(i);
      if (ch === ".") out += dot(x + 0.2, 14, sw);
      else if (ch === ",") {                 // 逗号要有往下的一撇，不然「2,307」会被看成两点几
        out += dot(x + 0.2, 14, sw) + '<path d="M' + r2(x + 0.2 + sw * 0.72) + " " + r2(14 + sw * 0.6) + "L" + r2(x + 0.2 - sw * 0.1) + " " + r2(14 + sw + 2.7) +
          '" fill="none" stroke="currentColor" stroke-width="' + r2(sw * 0.74) + '"/>';
      }
      else if (ch === ":") out += dot(x + 0.2, 3.3, sw) + dot(x + 0.2, 10.7, sw);
      else if (GLYPH[ch]) {
        for (k = 0; k < GLYPH[ch].length; k++) {
          g = GLYPH[ch][k];
          out += '<path transform="translate(' + r2(x) + " " + r2(sw / 2) + ')" d="' + g[0] +
            '" fill="none" stroke="currentColor" stroke-width="' + r2(sw * (g[1] || 1)) + '" stroke-linejoin="round"/>';
        }
      }
      x += (NARROW[ch] || 10) + gap;
    }
    var W = x - gap + sw / 2, H = 14 + sw;
    el.classList.remove("is-plain");
    el.setAttribute("role", "img");
    el.setAttribute("aria-label", text);
    el.innerHTML = '<svg viewBox="0 0 ' + r2(W) + " " + r2(H) + '" style="width:' + (W / H).toFixed(3) +
      'em;overflow:visible" fill="currentColor" aria-hidden="true" focusable="false">' + out + "</svg>";
  }

  /* ── 3. 弦能回路 ──
     每一步是 <li class="is-done|is-now|is-todo|is-fault" data-cost="312 弦能" data-time="0.4 s">，后两项是这一步花了多少，可以不写。
     主题的样式表先把文字排好，这里量出每一步的位置，再画线。
     三种画法：纸片是一根红线穿过吊牌，大厅是带折角的走线和菱形，平板是星座。 */
  function stateOf(li) {
    var c = li.classList;
    return c.contains("is-fault") ? "fault" : c.contains("is-now") ? "now" : c.contains("is-todo") ? "todo" : "done";
  }
  function walkedTo(p) {            // 走到了第几步；一步都没走是 -1
    var k = -1, i;
    for (i = 0; i < p.length; i++) if (p[i].state !== "todo") k = i;
    return k;
  }
  function finished(p) {            // 没有进行中的，也没有还没走的，就是走完了
    return p.every(function (t) { return t.state === "done" || t.state === "fault"; });
  }
  function line(d, todo) {
    return '<path class="ln' + (todo ? " is-todo" : "") + '" d="' + d + '"/>';
  }
  function star(x, y, k, cls) {
    return '<path class="' + cls + '" transform="translate(' + r1(x) + " " + r1(y) + ") scale(" + k + ')" d="' + STAR + '"/>';
  }

  var ROUTE = {};

  // 纸片：线从钉住那句话的图钉出发，穿过每张吊牌的孔。走完了，线头再钉一颗；没走完，线头虚着垂下来
  ROUTE.paper = function (p, W, H, fig) {
    var e = p.map(function (t) { return { x: t.x, y: t.y + 11 }; });
    var m = e.length - 1, last = walkedTo(p), done = finished(p), i, d, mid;
    var cap = fig.querySelector("figcaption");
    var pin = cap ? { x: cap.offsetLeft + 14, y: cap.offsetTop + cap.offsetHeight / 2 }
                  : { x: Math.max(14, e[0].x - 74), y: e[0].y - 25 };
    function hop(a, b) {
      mid = (a.x + b.x) / 2;
      return "Q" + r1(mid) + " " + r1(Math.max(a.y, b.y) + Math.abs(b.x - a.x) * 0.21) + " " + r1(b.x) + " " + r1(b.y);
    }
    var first = "Q" + r1(pin.x + (e[0].x - pin.x) * 0.32) + " " + r1(e[0].y + 9) + " " + r1(e[0].x) + " " + r1(e[0].y);
    var tailEnd = { x: Math.min(W - 16, e[m].x + 72), y: e[m].y - 27 };
    var tail = "Q" + r1(e[m].x + 40) + " " + r1(e[m].y + (done ? 7 : -9)) + " " + r1(tailEnd.x) + " " + r1(tailEnd.y);

    var s = "", from;
    if (last >= 0) {
      d = "M" + r1(pin.x) + " " + r1(pin.y) + first;
      for (i = 1; i <= last; i++) d += hop(e[i - 1], e[i]);
      if (done) d += tail;
      s += line(d, false);
    }
    if (!done) {
      from = last >= 0 ? e[last] : pin;
      d = "M" + r1(from.x) + " " + r1(from.y);
      if (last < 0) d += first;
      for (i = Math.max(1, last + 1); i <= m; i++) d += hop(e[i - 1], e[i]);
      d += tail;
      s += line(d, true);
    }
    s += pinAt(pin);
    if (done) s += pinAt(tailEnd);
    return { svg: s, costs: [] };   // 花费由样式表印在吊牌的票根上
  };
  function pinAt(q) {
    return '<g class="pin" transform="translate(' + r1(q.x) + " " + r1(q.y) + ')"><circle r="7"/><circle class="shine" cx="-2.4" cy="-2.4" r="2"/></g>';
  }

  // 大厅：一条水平走线，节点是菱形。花了东西的那一段向上折一下，把数字托在折起来的地方
  ROUTE.lobby = function (p, W) {
    var y = p[0].y, m = p.length - 1, last = walkedTo(p), done = finished(p), i;
    for (i = 1; i <= m; i++) y = Math.min(y, p[i].y);
    y -= 30;
    var s = "", costs = [], a, b, c, fl, pitch, on, t;
    var sx = Math.max(10, p[0].x - 60), ex = Math.min(W - 6, p[m].x + 58);

    on = last >= 0;
    s += line("M" + r1(sx) + " " + y + "H" + r1(p[0].x - 14), !on);
    s += '<circle class="end' + (on ? "" : " is-todo") + '" cx="' + r1(sx) + '" cy="' + y + '" r="3.5"/>';

    for (i = 0; i < m; i++) {
      on = i < last;
      a = p[i].x + 14; b = p[i + 1].x - 14; pitch = p[i + 1].x - p[i].x;
      if (on && p[i + 1].cost.length && pitch > 96) {
        fl = Math.max(14, Math.min(22, pitch * 0.14));
        c = Math.max(36 + fl, Math.min(pitch - 36 - fl, pitch * 0.56)) + p[i].x;
        s += line("M" + r1(a) + " " + y + "H" + r1(c - fl - 18) + "L" + r1(c - fl) + " " + (y - 18) +
          "H" + r1(c + fl) + "L" + r1(c + fl + 18) + " " + y + "H" + r1(b), false);
        // 折起来的那一段：上面托着第一项，下面的凹口里塞第二项
        costs.push({ x: c, y: y - 23, text: p[i + 1].cost[0] });
        if (p[i + 1].cost[1]) costs.push({ x: c, y: y - 15, text: p[i + 1].cost[1], under: true });
      } else {
        s += line("M" + r1(a) + " " + y + "H" + r1(b), !on);
        if (on && p[i + 1].cost.length) {     // 太挤就不折了，数字直接写在线的上面和下面
          c = (p[i].x + p[i + 1].x) / 2;
          costs.push({ x: c, y: y - 4, text: p[i + 1].cost[0] });
          if (p[i + 1].cost[1]) costs.push({ x: c, y: y + 4, text: p[i + 1].cost[1], under: true });
        }
      }
    }
    s += line("M" + r1(p[m].x + 14) + " " + y + "H" + r1(ex - 8), !done);
    s += '<rect class="end' + (done ? "" : " is-todo") + '" x="' + r1(ex - 8) + '" y="' + (y - 4) + '" width="8" height="8"/>';

    for (i = 0; i <= m; i++) {
      t = p[i].state;
      s += '<g transform="translate(' + r1(p[i].x) + " " + y + ') rotate(45)">';
      if (t === "now") s += '<rect class="nd is-now" x="-12" y="-12" width="24" height="24"/><rect class="core" x="-4.5" y="-4.5" width="9" height="9"/>';
      else if (t === "fault") s += '<rect class="nd is-fault" x="-11" y="-11" width="22" height="22"/><path class="cross" d="M-5 0H5M0-5V5"/>';
      else s += '<rect class="nd is-' + t + '" x="-10" y="-10" width="20" height="20"/>';
      s += "</g>";
    }
    return { svg: s, costs: costs };
  };

  // 平板：夜空里的一串星。走过的是亮着的四角星，正在走的套一圈，还没走的是空心小圆
  ROUTE.tablet = function (p, W, H) {
    var q = p.map(function (t) { return { x: t.x, y: t.y - 32, state: t.state, cost: t.cost }; });
    var m = q.length - 1, last = walkedTo(p), done = finished(p), i, d, t;
    var s = "", costs = [];
    var cx = r1(W / 2), cy = r1(H + 294);
    s += '<circle class="arc" cx="' + cx + '" cy="' + cy + '" r="360"/><circle class="arc" cx="' + cx + '" cy="' + cy +
      '" r="400"/><circle class="arc is-dash" cx="' + cx + '" cy="' + cy + '" r="440"/>';

    var a = { x: Math.max(10, q[0].x - 42), y: q[0].y + 6 };
    var z = { x: Math.min(W - 10, q[m].x + 40), y: q[m].y + 8 };
    function pt(o) { return r1(o.x) + " " + r1(o.y); }

    if (last >= 0) {
      d = "M" + pt(a);
      for (i = 0; i <= last; i++) d += "L" + pt(q[i]);
      if (done) d += "L" + pt(z);
      s += line(d, false);
    }
    if (!done) {
      d = "M" + pt(last >= 0 ? q[last] : a);
      for (i = last + 1; i <= m; i++) d += "L" + pt(q[i]);
      d += "L" + pt(z);
      s += line(d, true);
    }
    s += '<circle class="end' + (last >= 0 ? "" : " is-todo") + '" cx="' + r1(a.x) + '" cy="' + r1(a.y) + '" r="2"/>';
    s += '<circle class="end' + (done ? "" : " is-todo") + '" cx="' + r1(z.x) + '" cy="' + r1(z.y) + '" r="1.8"/>';

    for (i = 0; i <= m; i++) {
      t = q[i];
      if (t.state === "now") {
        s += '<circle class="ring" cx="' + r1(t.x) + '" cy="' + r1(t.y) + '" r="19"/><circle class="ring is-dash" cx="' + r1(t.x) +
          '" cy="' + r1(t.y) + '" r="25"/>' + star(t.x, t.y, 1.25, "nd is-now");
      } else if (t.state === "fault") {
        s += '<circle class="ring is-fault" cx="' + r1(t.x) + '" cy="' + r1(t.y) + '" r="14"/>' + star(t.x, t.y, 0.85, "nd is-fault");
      } else if (t.state === "todo") {
        s += '<circle class="nd is-todo" cx="' + r1(t.x) + '" cy="' + r1(t.y) + '" r="5"/>';
      } else {
        s += star(t.x, t.y, 0.85, "nd is-done");
      }
      if (i > 0 && i <= last && t.cost.length) {
        costs.push({ x: (q[i - 1].x + t.x) / 2, y: (q[i - 1].y + t.y) / 2 - 7, text: t.cost.join("\n") });
      }
    }
    return { svg: s, costs: costs };
  };

  function drawRoute(fig) {
    each(fig.querySelectorAll(".sb-route-art,.sb-route-cost"), function (old) { old.remove(); });
    var list = fig.querySelector(".sb-route-steps");
    var W = Math.max(fig.clientWidth, fig.scrollWidth), H = fig.clientHeight;   // 放不下时回路会横向滚动，画布按滚动后的全宽算
    if (!list || !list.children.length || !W || !H) return;
    // 容器宽度带小数时，按整数画的画布会宽出不到一像素，逼出一条滚动条；放得下就不许它比容器宽
    var fits = fig.scrollWidth <= fig.clientWidth;
    var p = Array.prototype.map.call(list.children, function (li) {
      return {
        x: list.offsetLeft + li.offsetLeft + li.offsetWidth / 2,
        y: list.offsetTop + li.offsetTop,
        state: stateOf(li),
        cost: [li.getAttribute("data-cost"), li.getAttribute("data-time")].filter(Boolean)
      };
    });
    var art = (ROUTE[look()] || ROUTE.paper)(p, W, H, fig);
    fig.insertAdjacentHTML("beforeend", '<svg class="sb-route-art"' + (fits ? ' style="max-width:100%"' : "") + ' width="' + W + '" height="' + H +
      '" viewBox="0 0 ' + W + " " + H + '" aria-hidden="true" focusable="false">' + art.svg + "</svg>");
    art.costs.forEach(function (c) {
      var tag = document.createElement("span");
      tag.className = "sb-route-cost" + (c.under ? " is-under" : "");
      tag.textContent = c.text;
      tag.style.left = r1(c.x) + "px";
      tag.style.top = r1(c.y) + "px";
      fig.appendChild(tag);
    });
  }

  /* ── 回放：把一条回路从第一环走到它实际停下的那一环 ──
     Starboard.replay(fig, { gap: 每一环停多少毫秒, onStep: function (第几环, 是否走完) {} })，返回一个用来中途停下的函数。
     走的时候只改每一环的 is-xxx，走完恢复原样。系统设了「减少动态效果」就直接跳到结果。 */
  var STATES = ["is-done", "is-now", "is-todo", "is-fault"];
  function replay(fig, opt) {
    opt = opt || {};
    var list = fig.querySelector(".sb-route-steps");
    if (!list || !list.children.length) return function () {};
    if (fig.sbStop) fig.sbStop();
    var items = Array.prototype.slice.call(list.children);
    var finals = items.map(stateOf);
    var still = window.matchMedia && window.matchMedia("(prefers-reduced-motion:reduce)").matches;
    var gap = opt.gap || 700, timer = 0, at = 0, grown = 0, last = -1, i;
    for (i = 0; i < finals.length; i++) if (finals[i] !== "todo") last = i;

    function paint(k) {               // k 是正在走的那一环；k 超过最后一环就是恢复原样
      var over = k > last;
      items.forEach(function (li, j) {
        var st = over ? finals[j] : j < k ? (finals[j] === "fault" ? "fault" : "done") : j === k ? "now" : "todo";
        STATES.forEach(function (c) { li.classList.remove(c); });
        li.classList.add("is-" + st);
      });
      drawRoute(fig);
      if (!over && !still) grow();
      if (opt.onStep) opt.onStep(over ? last : k, over);
    }
    function grow() {                 // 新走出来的那一段线，画出来而不是蹦出来
      var lines = fig.querySelectorAll(".sb-route-art .ln:not(.is-todo)");
      var ln = lines[lines.length - 1];
      if (!ln || !ln.getTotalLength) return;
      var len = ln.getTotalLength(), from = lines.length > 1 ? 0 : Math.min(grown, len);
      grown = lines.length > 1 ? 0 : len;
      ln.style.strokeDasharray = r1(len) + " " + r1(len);
      ln.style.strokeDashoffset = r1(len - from);
      ln.getBoundingClientRect();
      ln.style.transition = "stroke-dashoffset " + Math.round(gap * 0.75) + "ms ease-out";
      ln.style.strokeDashoffset = "0";
    }
    function tick() {
      paint(at);
      if (at > last) { fig.sbStop = null; return; }
      at += 1;
      timer = window.setTimeout(tick, gap);
    }
    function stop() {
      window.clearTimeout(timer);
      fig.sbStop = null;
      if (at <= last + 1) { at = last + 1; paint(at); }
    }
    if (still || last < 0) { at = last + 1; paint(at); return function () {}; }
    fig.sbStop = stop;
    tick();
    return stop;
  }

  /* ── 4. 星图 ──
     <div class="sb-map">
       <button class="sb-map-node is-main"><span>星绘</span></button>
       <button class="sb-map-node" data-kin="誓约"><span>星绘/誓约</span><small>誓约</small></button> …
     </div>
     is-main 放正中。别的星落在交错的格子上（偶数行在整格，奇数行错开半格），所以名字不会互相压住。
     data-kin 相同的算一组：每组先在主星旁边占一个位置，再一颗颗往外长，一组画一支连线。
     高度跟着星的多少走，由这里写到元素上；主星的高度写在 --sb-map-cy，给主题画背景用；
     格子窄的时候名字也跟着收窄，宽度写在 --sb-map-label。
     主星上方的星加 is-up，名字翻到星的上面，免得被从主星来的连线压住。 */
  function drawMap(el) {
    each(el.querySelectorAll(".sb-map-art"), function (old) { old.remove(); });
    var W = el.clientWidth, main = el.querySelector(".sb-map-node.is-main");
    if (!W || !main) return;
    var rest = Array.prototype.filter.call(el.querySelectorAll(".sb-map-node"), function (b) { return b !== main; });
    var n = rest.length, half = Math.max(70, W / 2 - 72);
    var kx = Math.floor(half / 118), px = kx ? half / kx : half * 2, py = 72;      // 一格最窄 118，名字最宽 132
    el.style.setProperty("--sb-map-label", Math.min(132, Math.floor(px) - 8) + "px");
    var free = [], groups = [], seen = {}, r, j, odd, u, going, up = 0, down = 0, svg = "";

    function near(a) { return a.u * a.u + a.r * a.r + Math.abs(a.r) * 0.01; }      // 离主星多远。一样远时先用中间那一行
    function angle(a) { return (Math.atan2(a.r * py, a.u * px) + Math.PI) % (2 * Math.PI); }   // 从正左边起，顺时针
    function take(grp, slot) { grp.at.push(slot); free.splice(free.indexOf(slot), 1); }

    for (r = -n; r <= n; r++) {
      odd = Math.abs(r) % 2;
      for (j = -kx; j <= kx - odd; j++) {
        u = j + odd / 2;
        if (r || u) free.push({ u: u, r: r });
      }
    }
    free.sort(function (a, b) { return near(a) - near(b) || angle(a) - angle(b); });

    each(rest, function (b) {
      var kin = b.getAttribute("data-kin") || "";
      if (!seen[kin]) groups.push(seen[kin] = { nodes: [], at: [] });
      seen[kin].nodes.push(b);
    });

    // 每组先在主星旁边占一个位置，各组绕着主星分开
    var ring = free.slice(0, Math.max(groups.length, Math.min(6, free.length)));
    ring.sort(function (a, b) { return angle(a) - angle(b); });
    each(groups, function (grp, gi) { take(grp, ring[Math.floor(gi * ring.length / groups.length)]); });

    // 然后一轮一轮往外长：挑一个离自己这组最近、又不太偏的空位
    for (going = true; going;) {
      going = false;
      each(groups, function (grp) {
        if (grp.at.length >= grp.nodes.length) return;
        var best = null, cost = 0;
        each(free, function (slot) {
          var c = Infinity;
          each(grp.at, function (p) { c = Math.min(c, (slot.u - p.u) * (slot.u - p.u) + (slot.r - p.r) * (slot.r - p.r)); });
          c += near(slot) * 0.35;
          if (!best || c < cost - 1e-9) { best = slot; cost = c; }
        });
        take(grp, best);
        going = true;
      });
    }

    each(groups, function (grp) { each(grp.at, function (p) { up = Math.max(up, -p.r); down = Math.max(down, p.r); }); });
    var cx = W / 2, cy = (up ? 62 : 36) + up * py, H = cy + down * py + 64;
    if (el.style.height !== H + "px") el.style.height = H + "px";
    el.style.setProperty("--sb-map-cy", cy + "px");
    main.style.left = r1(cx) + "px";
    main.style.top = r1(cy) + "px";

    each(groups, function (grp, gi) {
      var linked = [{ x: cx, y: cy }], left = [], d = "";
      each(grp.nodes, function (node, ni) {
        var p = grp.at[ni], q = gi * 7 + ni * 3;       // 挪开一点点，看着不像表格
        var pt = { x: cx + p.u * px + q * 5 % 7 - 3, y: cy + p.r * py + q * 3 % 9 - 4 };
        node.style.left = r1(pt.x) + "px";
        node.style.top = r1(pt.y) + "px";
        node.classList.toggle("is-up", p.r < 0);
        left.push(pt);
      });
      // 连线：每次接上离已经连好的那些最近的一颗
      while (left.length) {
        var pick = null;
        each(left, function (to) {
          each(linked, function (from) {
            var dd = (to.x - from.x) * (to.x - from.x) + (to.y - from.y) * (to.y - from.y);
            if (!pick || dd < pick.dd) pick = { dd: dd, from: from, to: to };
          });
        });
        d += "M" + r1(pick.from.x) + " " + r1(pick.from.y) + "L" + r1(pick.to.x) + " " + r1(pick.to.y);
        linked.push(pick.to);
        left.splice(left.indexOf(pick.to), 1);
      }
      svg += line(d, false);
    });
    el.insertAdjacentHTML("afterbegin", '<svg class="sb-map-art" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H +
      '" aria-hidden="true" focusable="false">' + svg + "</svg>");
  }

  /* ── 5. 评分：选到几，就把 1 到几都标成 is-lit ── */
  function syncScore(box) {
    var on = box.querySelector("input:checked"), v = on ? Number(on.value) : 0;
    each(box.querySelectorAll("label"), function (l) {
      var input = l.querySelector("input");
      var n = input ? Number(input.value) : 0;
      l.classList.toggle("is-lit", n > 0 && n <= v);
      l.classList.toggle("is-on", n === v);
    });
  }

  /* ── 重画 ── */
  function redraw(el) {
    if (el.classList.contains("sb-map")) drawMap(el);
    else drawRoute(el);
  }
  // 等到下一帧再重画：重画会改高度，在回调里直接改，浏览器会报「ResizeObserver loop」
  var watcher = window.ResizeObserver ? new ResizeObserver(function (entries) {
    requestAnimationFrame(function () {
      entries.forEach(function (en) { if (!en.target.sbStop && en.target.isConnected) redraw(en.target); });
    });
  }) : null;
  var watched = window.WeakSet ? new WeakSet() : null;

  function refresh(scope) {
    scope = scope || document;
    each(scope.querySelectorAll(".sb-num[data-digits]"), drawNum);
    each(scope.querySelectorAll(".sb-route,.sb-map"), function (el) {
      redraw(el);
      if (watcher && watched && !watched.has(el)) { watched.add(el); watcher.observe(el); }
    });
    each(scope.querySelectorAll(".sb-score"), syncScore);
  }

  document.addEventListener("click", function (ev) {
    var b = ev.target && ev.target.closest ? ev.target.closest("[data-set-look]") : null;
    if (b) setLook(b.getAttribute("data-set-look"));
  });
  document.addEventListener("change", function (ev) {
    var box = ev.target && ev.target.closest ? ev.target.closest(".sb-score") : null;
    if (box) syncScore(box);
  });
  // 几选一：左右方向键换一个
  document.addEventListener("keydown", function (ev) {
    var step = ev.key === "ArrowRight" || ev.key === "ArrowDown" ? 1 : ev.key === "ArrowLeft" || ev.key === "ArrowUp" ? -1 : 0;
    var b = step && ev.target && ev.target.closest ? ev.target.closest('[role="radiogroup"] button') : null;
    if (!b) return;
    var all = b.parentElement.querySelectorAll("button:not([disabled])");
    var next = all[(Array.prototype.indexOf.call(all, b) + step + all.length) % all.length];
    ev.preventDefault();
    next.focus();
    next.click();
  });

  function start() {
    if (LOOKS.indexOf(html.getAttribute("data-look")) < 0) html.setAttribute("data-look", LOOKS[0]);
    syncLooks();
    refresh();
    if (!watcher) window.addEventListener("resize", function () { refresh(); });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { refresh(); });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();

  window.Starboard = { looks: LOOKS.slice(), look: look, setLook: setLook, refresh: refresh, replay: replay };
})();
