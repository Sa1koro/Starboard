/* 星图试用页：把面板的页面脚本接到浏览器里的设定库上。
   页面脚本只认一个口子 StarboardAPI.post(名字, 内容)（见 design/pages/pages.js 开头）。面板里它通到后端（live.js），
   这里没有后端：问星图的（名字是 lore）交给 lore.js 在浏览器里查真的设定库，别的三页交给 demo-data.js 那份编的示例。

   设定库的数据有三兆多（传输时压到一兆左右），打开星图才去取，取一次就留着。
   数据文件的地址和设定库的五个总数写在页面顶上那一条的属性里，由 tools/site_build.py 填。 */
(function () {
  "use strict";

  var bar = document.querySelector("[data-lore]");
  var note = bar.querySelector("[data-lore-state]");
  var demo = window.StarboardDemo;
  var stats = JSON.parse(bar.getAttribute("data-stats"));
  var ready = null;

  // 没写要看哪一页，就直接到星图。页面脚本排在这个文件后面，它读地址的时候已经改好了
  if (!location.hash) {
    try { history.replaceState(null, "", "#atlas"); } catch (e) { location.hash = "#atlas"; }
  }

  function say(state, text) {
    note.setAttribute("data-state", state);
    note.textContent = text;
  }
  function library() {
    if (ready) return ready;
    say("wait", "正在取设定库");
    ready = new Promise(function (done, fail) {
      var tag = document.createElement("script");
      tag.src = bar.getAttribute("data-lore");
      tag.onload = function () {
        if (!window.StarboardLoreData) { fail(new Error("设定库的数据没有读全")); return; }
        try { done(window.StarboardLore.open(window.StarboardLoreData)); } catch (e) { fail(e); }
      };
      tag.onerror = function () {
        tag.parentNode.removeChild(tag);
        fail(new Error("设定库的数据没有取到，看看网络是不是断了"));
      };
      document.head.appendChild(tag);
    });
    ready.then(function () { say("on", "设定库已就绪"); }, function () {
      ready = null;                                   // 下次再问就重新取
      say("fault", "设定库没取到");
    });
    return ready;
  }

  // 地址里写了 ?tab=probe（或者 aliases）：页面摆好以后替访客点一下那个页签。官网首页上「试一句话」的链接用的就是这个
  var tab = /[?&]tab=(aliases|probe)(?:&|$)/.exec(location.search);
  function openTab() {
    var b = tab && location.hash === "#atlas" ? document.querySelector('[data-tabs="atlas"] [data-tab="' + tab[1] + '"]') : null;
    tab = null;                                       // 只替他点这一回
    if (b) b.click();
  }

  window.StarboardAPI = {
    post: function (name, body) {
      if (name === "lore") return library().then(function (lore) { return lore.ask(body || {}); });
      return demo.post(name, body).then(function (res) {
        if (name === "panel" && body && body.action === "boot" && res && res.ok) {
          res.lore = stats;                           // 首页上「星图」那一格的数，用真库的
          if (tab) window.setTimeout(openTab, 0);     // 等页面脚本把这一页摆出来
        }
        return res;
      });
    }
  };
})();
