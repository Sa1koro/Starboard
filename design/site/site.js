/* 官网首页自己的四件小动作。零件怎么画归 starboard.js，这里只管这一页：
   1. 首屏那条弦能回路：进了视野走一遍，点「再走一遍」重走，两个气泡跟着回路出现；
   2. 星空板那张截图：三套房间外观换着看；
   3. 滚到哪一节，上面的页签就亮哪一个；
   4. 点一张图，它在页面里放大，滚轮缩放，再点一下收回去。
   没有脚本时页面照样能读：气泡直接显示，截图停在纸片，页签停在第一个，点图直接打开图片文件。 */
(function () {
  "use strict";
  function each(list, fn) { Array.prototype.forEach.call(list, fn); }
  var still = window.matchMedia && window.matchMedia("(prefers-reduced-motion:reduce)").matches;

  /* ── 1. 回路 ── */
  var fig = document.getElementById("st-route");
  var talk = document.getElementById("st-talk");
  var again = document.getElementById("st-replay");
  function show(k) {
    if (!talk) return;
    each(talk.querySelectorAll("[data-at]"), function (m) {
      m.classList.toggle("is-wait", Number(m.getAttribute("data-at")) > k);
    });
  }
  function play() {
    if (!fig || !window.Starboard) return;
    show(-1);
    window.Starboard.replay(fig, { gap: 950, onStep: function (k, over) { show(over ? 99 : k); } });
  }
  if (fig && window.Starboard) {
    if (again) again.addEventListener("click", play);
    if (!still) {
      var started = false;
      var begin = function () { if (!started) { started = true; window.setTimeout(play, 500); } };
      if (window.IntersectionObserver) {
        var seen = new IntersectionObserver(function (entries) {
          entries.forEach(function (en) { if (en.isIntersecting) { seen.disconnect(); begin(); } });
        }, { threshold: 0.6 });
        if (document.readyState === "complete") seen.observe(fig);
        else window.addEventListener("load", function () { seen.observe(fig); });
      } else {
        window.addEventListener("load", begin);
      }
    }
  }

  /* ── 2. 换外观看截图 ── */
  var shot = document.getElementById("st-shot");
  var big = document.getElementById("st-shot-link");
  var picks = document.querySelectorAll("[data-src][role=radio]");
  var warmed = false;
  function warm() {              // 另外两张等有人要换了再取
    if (warmed) return;
    warmed = true;
    each(picks, function (b) { new Image().src = b.getAttribute("data-src"); });
  }
  each(picks, function (b) {
    b.addEventListener("pointerenter", warm);
    b.addEventListener("focus", warm);
    b.addEventListener("click", function () {
      if (!shot) return;
      each(picks, function (o) {
        var on = o === b;
        o.classList.toggle("is-on", on);
        o.setAttribute("aria-checked", on ? "true" : "false");
        o.tabIndex = on ? 0 : -1;
      });
      shot.src = b.getAttribute("data-src");
      if (big) big.href = b.getAttribute("data-src");
      shot.alt = b.getAttribute("data-alt") || "";
    });
  });

  /* ── 3. 页签跟着滚动走 ── */
  var tabs = document.querySelectorAll(".st-nav a[href^='#']");
  function light(id) {
    each(tabs, function (a) {
      var on = a.getAttribute("href") === "#" + id;
      a.classList.toggle("is-on", on);
      if (on) a.setAttribute("aria-current", "location"); else a.removeAttribute("aria-current");
    });
  }
  if (tabs.length && window.IntersectionObserver) {
    var first = tabs[0].getAttribute("href").slice(1);
    var hero = document.querySelector(".st-hero");
    var spy = new IntersectionObserver(function (entries) {
      // 回到页首时压着线的是首屏，它没有自己的页签，算作第一节
      entries.forEach(function (en) { if (en.isIntersecting) light(en.target === hero ? first : en.target.id); });
    }, { rootMargin: "-38% 0px -60% 0px" });   // 视野里靠上的一条线，哪一节压着它就算在看哪一节
    each(tabs, function (a) {
      var sec = document.getElementById(a.getAttribute("href").slice(1));
      if (sec) spy.observe(sec);
    });
    if (hero) spy.observe(hero);
  }

  /* ── 4. 点图放大 ──
     点一张带框的图，它从原地放大到眼前。滚轮（触屏上是两指）缩放，按住拖着看，再点一下收回原处，Esc 也行。
     放大用的就是小图那一个文件，不另外取。页面不锁滚动：这一层盖住整个窗口，滚轮和手指都由它自己接着。 */
  var TOP = 58, BOTTOM = 70, SIDE = 18;             // 上面留给右上角那张小纸条，下面留给说明
  var box = null, pic, pct, cap, bar, less, more, shut;
  var link = null, thumb = null;                    // 点的是哪个链接，和它里面那张小图
  var nw = 1, nh = 1;                               // 原图多大
  var fit = { x: 0, y: 0, w: 0, h: 0 };             // 「正好一屏」时摆在哪、多大
  var z = 1, zmax = 3, x = 0, y = 0;                // 在「正好一屏」之上放大了几倍；图的左上角在哪
  var touches = {}, grip = null, pinch = null, moved = false, flight = null, closing = false, since = 0;

  function make(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }
  function button(cls, text, label, act) {
    var b = make("button", cls, text);
    b.type = "button";
    b.setAttribute("aria-label", label);
    b.title = label;
    b.addEventListener("click", act);
    return b;
  }
  function measure() {                              // 正好一屏：四周留边，不比原图更大。最多能放到原图的两倍，小图至少三倍
    var vw = window.innerWidth, vh = window.innerHeight;
    var s = Math.max(0.02, Math.min((vw - 2 * SIDE) / nw, (vh - TOP - BOTTOM) / nh, 1));
    fit.w = nw * s; fit.h = nh * s;
    fit.x = (vw - fit.w) / 2; fit.y = TOP + (vh - TOP - BOTTOM - fit.h) / 2;
    zmax = Math.max(3, 2 / s);
  }
  function place() {                                // 把图摆好。放不满的方向居中，放得满的方向不让图的边离开窗口
    var vw = window.innerWidth, vh = window.innerHeight, w = fit.w * z, h = fit.h * z;
    x = w <= vw - 2 * SIDE ? (vw - w) / 2 : Math.min(SIDE, Math.max(vw - SIDE - w, x));
    y = h <= vh - TOP - BOTTOM ? TOP + (vh - TOP - BOTTOM - h) / 2 : Math.min(TOP, Math.max(vh - BOTTOM - h, y));
    x = Math.round(x); y = Math.round(y);
    pic.style.width = w + "px";
    pic.style.height = h + "px";
    pic.style.transform = "translate(" + x + "px," + y + "px)";
    pct.textContent = Math.round(z * 100) + "%";
    box.classList.toggle("is-zoomed", z > 1.005);
    less.disabled = z <= 1.005;
    more.disabled = z >= zmax - 0.005;
  }
  function zoomTo(next, cx, cy) {                   // 放大到 next 倍，(cx, cy) 这一点底下的东西不动。不给就以窗口正中为准
    next = Math.min(zmax, Math.max(1, next));
    if (cx == null) { cx = window.innerWidth / 2; cy = window.innerHeight / 2; }
    x = cx - (cx - x) * next / z;
    y = cy - (cy - y) * next / z;
    z = next;
    place();
  }
  function small() {                                // 图回到小图那儿的样子：缩到一样大，小图没露出来的部分裁掉（那几张只露着上半截）
    var r = thumb.getBoundingClientRect(), w = fit.w * z, h = fit.h * z, s = Math.max(r.width / w, r.height / h);
    return {
      transform: "translate(" + r.left + "px," + r.top + "px) scale(" + s + ")",
      clipPath: "inset(0 " + Math.max(0, 100 - r.width / s / w * 100) + "% " + Math.max(0, 100 - r.height / s / h * 100) + "% 0)"
    };
  }
  function large() { return { transform: "translate(" + x + "px," + y + "px) scale(1)", clipPath: "inset(0 0% 0% 0)" }; }
  function land() { if (flight) flight.finish(); }  // 还在飞的时候就动了手：直接落到位
  function fly(opening, then) {
    if (still || !pic.animate) { window.setTimeout(then, 0); return; }
    var trip = pic.animate(opening ? [small(), large()] : [large(), small()], {
      duration: opening ? 320 : 240, easing: opening ? "cubic-bezier(.2,.8,.25,1)" : "cubic-bezier(.4,0,.8,.4)", fill: "both"
    });
    flight = trip;
    trip.onfinish = function () {                   // 落地的消息晚一步才到，这时候可能已经起飞了下一趟，所以只收自己这一趟
      trip.cancel();
      if (flight === trip) flight = null;
      then();
    };
  }
  function shutNow() {
    if (!box || box.hidden || closing) return;
    closing = true;
    land();
    box.classList.remove("is-open");
    fly(false, function () {
      box.hidden = true;
      thumb.style.visibility = "";
      pic.removeAttribute("src");
      closing = false;
      link.focus({ preventScroll: true });
    });
  }
  function hold() {                                 // 按着的手指数变了，重新记起点：一根是拖，两根是捏
    var ids = Object.keys(touches), a = touches[ids[0]], b = touches[ids[1]];
    grip = pinch = null;
    if (b) { pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, z: z }; moved = true; }
    else if (a) grip = { px: a.x, py: a.y, x: x, y: y };
    box.classList.toggle("is-held", ids.length > 0);
  }
  function build() {
    box = make("div", "st-zoom");
    box.hidden = true;
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-label", "放大看图");
    pic = make("img", "st-zoom-img");
    pic.draggable = false;
    bar = make("div", "st-zoom-bar");
    less = button("st-zoom-step", "\u2212", "缩小", function () { zoomTo(z / 1.4); });
    pct = make("span", "st-zoom-pct");
    pct.setAttribute("aria-live", "polite");
    more = button("st-zoom-step", "+", "放大", function () { zoomTo(z * 1.4); });
    shut = button("st-zoom-shut", "收回", "把图收回去", shutNow);
    [less, pct, more, shut].forEach(function (node) { bar.appendChild(node); });
    cap = make("p", "st-zoom-cap");
    cap.appendChild(make("span"));
    cap.appendChild(make("small", "", window.matchMedia && window.matchMedia("(pointer:coarse)").matches
      ? "两指缩放 · 按住拖着看 · 点一下收回" : "滚轮缩放 · 按住拖着看 · 再点一下收回"));
    [pic, bar, cap].forEach(function (node) { box.appendChild(node); });
    document.body.appendChild(box);

    box.addEventListener("wheel", function (e) {
      e.preventDefault();
      land();
      var unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? window.innerHeight : 1;
      // 触控板上两指捏合，浏览器报的是按着 Ctrl 的滚轮，一次只有一点点，所以给它大一点的步子
      zoomTo(z * Math.exp(-e.deltaY * unit * (e.ctrlKey ? 0.01 : 0.0018)), e.clientX, e.clientY);
    }, { passive: false });
    box.addEventListener("pointerdown", function (e) {
      if (e.button || bar.contains(e.target)) return;
      land();
      if (!Object.keys(touches).length) moved = false;
      touches[e.pointerId] = { x: e.clientX, y: e.clientY };
      try { box.setPointerCapture(e.pointerId); } catch (err) { /* 抓不住也能拖，只是拖出窗口会断 */ }
      hold();
    });
    box.addEventListener("pointermove", function (e) {
      var t = touches[e.pointerId], ids, a, b;
      if (!t) return;
      t.x = e.clientX; t.y = e.clientY;
      if (pinch) {
        ids = Object.keys(touches); a = touches[ids[0]]; b = touches[ids[1]];
        zoomTo(pinch.z * Math.hypot(a.x - b.x, a.y - b.y) / pinch.d, (a.x + b.x) / 2, (a.y + b.y) / 2);
      } else if (grip) {
        if (Math.abs(t.x - grip.px) + Math.abs(t.y - grip.py) > 6) moved = true;   // 手抖的那一点不算拖
        if (moved) { x = grip.x + t.x - grip.px; y = grip.y + t.y - grip.py; place(); }
      }
    });
    function lift(e) {
      if (!touches[e.pointerId]) return;
      delete touches[e.pointerId];
      hold();
    }
    box.addEventListener("pointerup", lift);
    box.addEventListener("pointercancel", lift);
    box.addEventListener("click", function (e) {
      // 没拖也没捏，就是点了一下：收回去。习惯双击的人，第二下落在刚打开的那一瞬间，不算
      if (!bar.contains(e.target) && !moved && Date.now() - since > 400) shutNow();
    });
    document.addEventListener("keydown", function (e) {   // 挂在整页上：拖过图以后焦点不在按钮上，Esc 也得管用
      var k = e.key, stops, at;
      if (box.hidden || e.ctrlKey || e.metaKey || e.altKey) return;
      if (k === "Tab") {                            // 焦点只在这一层的几个按钮之间转
        stops = [less, more, shut].filter(function (b) { return !b.disabled; });
        at = stops.indexOf(document.activeElement);
        stops[at < 0 ? (e.shiftKey ? stops.length - 1 : 0) : (at + (e.shiftKey ? stops.length - 1 : 1)) % stops.length].focus();
      } else if (k === "Escape") shutNow();
      else if (k === "+" || k === "=") zoomTo(z * 1.4);
      else if (k === "-" || k === "_") zoomTo(z / 1.4);
      else if (k === "0") zoomTo(1);
      else if (k === "ArrowLeft") { x += 90; place(); }
      else if (k === "ArrowRight") { x -= 90; place(); }
      else if (k === "ArrowUp") { y += 90; place(); }
      else if (k === "ArrowDown") { y -= 90; place(); }
      else if (k !== "PageUp" && k !== "PageDown" && k !== "Home" && k !== "End") return;   // 这四个键别让底下的页面滚走
      e.preventDefault();
    });
    window.addEventListener("resize", function () {
      if (box.hidden) return;
      land(); measure(); place();
    });
  }
  function openUp(a) {
    var img = a.querySelector("img");
    if (!img || (box && !box.hidden)) return;
    if (!box) build();
    link = a; thumb = img;
    nw = img.naturalWidth || Number(img.getAttribute("width")) || 1;
    nh = img.naturalHeight || Number(img.getAttribute("height")) || 1;
    pic.src = img.currentSrc || img.src;            // 读者的系统设了「减少动态效果」时，这里拿到的是静态的那张
    pic.alt = img.alt;
    cap.firstChild.textContent = img.alt;
    touches = {}; z = 1; since = Date.now();
    measure();
    x = fit.x; y = fit.y;
    box.hidden = false;
    place();
    box.offsetWidth;                                // 先让浏览器记下起点，背景才会渐渐暗下来
    box.classList.add("is-open");
    thumb.style.visibility = "hidden";              // 小图像是被揭走了，框还留在纸上
    fly(true, function () {});
    shut.focus({ preventScroll: true });
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest ? e.target.closest("a.st-frame") : null;
    // 按着 Ctrl、Shift 这些键点的，是想在新标签页里打开图，不拦
    if (!a || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    if (!a.querySelector("img")) return;
    e.preventDefault();
    openUp(a);
  });
})();
