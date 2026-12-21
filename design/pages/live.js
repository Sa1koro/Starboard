/* 星空板 · 接到 AstrBot 面板上
   页面脚本只认一个口子：post(名字, 内容)，返回一个 Promise。这个文件把它接到面板给插件页的桥
   （window.AstrBotPluginView）上；静态稿用的那一份在 demo-data.js 里，两边返回的形状一样。

   插件页关在沙盒里：没有本地存储，不能自己发请求，剪贴板接口也用不了。数据全从这座桥走，
   桥把 post("panel", …) 送到插件注册的 /astrbot_plugin_xiaohui_core/panel，别的名字同理。 */
(function () {
  "use strict";

  var WAIT = 20000;                                   // 桥自己不会超时，也不能取消。等这么久没回音就算没连上

  var bridge = new Promise(function (done, fail) {
    function find() {
      var b = window.AstrBotPluginView;
      if (!b || typeof b.apiPost !== "function") { fail(new Error("这一页要从 AstrBot 面板的插件页里打开")); return; }
      Promise.resolve(typeof b.ready === "function" ? b.ready() : null).then(function () { done(b); }, fail);
    }
    // 桥的脚本是面板加在页面最末尾的，排在这个文件后面，要等整页读完才找得到
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", find);
    else find();
  });
  bridge.catch(function () {});                       // 没连上的原因留给第一次请求去说

  function within(ms, work) {
    return new Promise(function (done, fail) {
      var timer = setTimeout(function () { fail(new Error("面板 " + ms / 1000 + " 秒没有回应")); }, ms);
      work.then(function (v) { clearTimeout(timer); done(v); }, function (e) { clearTimeout(timer); fail(e); });
    });
  }

  window.StarboardAPI = {
    post: function (name, body) {
      return within(WAIT, bridge.then(function (b) { return b.apiPost(name, body || {}); })).catch(function (e) {
        throw e instanceof Error ? e : new Error(String(e || "请求没有成功"));
      });
    }
  };
})();
