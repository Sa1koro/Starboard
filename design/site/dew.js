/* 去朝露公馆的两道暗门。首页上不写门在哪，找得到的人自己进去。
   1. 首页：月亮贴纸点三下就落山。天亮了，它原来的地方留下一滴露水。
   2. 星图试用页：点开一段提到朝露公馆的设定，那四个字后面也挂着一滴。
   露水是一个链接，通到 dew/，那里是朝露公馆的说明书。
   只有带着说明书生成官网的时候，tools/site_build.py 才把这个文件和 dew.css 放进这两页。 */
(function () {
  "use strict";
  var DOOR = "dew/", NAME = "朝露公馆", KNOCKS = 3;

  function dew(cls) {
    var a = document.createElement("a");
    a.className = cls;
    a.href = DOOR;
    a.title = "一滴朝露";
    a.setAttribute("aria-label", "一滴朝露");
    return a;
  }

  /* ── 1. 月亮 ── */
  Array.prototype.forEach.call(document.querySelectorAll(".st-app .sb-sticker[data-s=moon]"), function (moon) {
    var knocks = 0;
    moon.addEventListener("click", function () {
      if (knocks === KNOCKS) return;                // 已经落下去了，露水还没出来的那一会儿
      knocks += 1;
      moon.classList.add("is-setting");
      moon.style.setProperty("--set", Math.round(moon.offsetHeight * knocks / KNOCKS) + "px");
      if (knocks < KNOCKS) return;
      window.setTimeout(function () {
        var drop = dew(moon.className.replace("is-setting", "is-dew"));
        var hidden = moon.parentNode.closest("[aria-hidden]");
        if (hidden) hidden.removeAttribute("aria-hidden");   // 贴纸是装饰，读屏时跳过；露水能点，不能跟着跳过
        moon.parentNode.replaceChild(drop, moon);
      }, 700);
    });
  });

  /* ── 2. 星图里的那四个字 ── */
  document.addEventListener("toggle", function (e) {
    var text = e.target.open && e.target.querySelector(".pg-text");
    var words = text && text.firstChild;
    if (!words || words.nodeType !== 3 || text.querySelector(".st-dew")) return;   // 收起来再点开，不挂第二滴
    var at = words.data.indexOf(NAME);
    if (at >= 0) text.insertBefore(dew("st-dew"), words.splitText(at + NAME.length));
  }, true);                                         // toggle 不往上冒，所以在往下走的时候接
})();
