(function () {
  "use strict";

  // 离线预览器关掉脚本时，三段说明仍然可以从头读到尾。
  var nav = document.querySelector(".sb-nav");
  var tabs = Array.from(nav.querySelectorAll("a"));
  nav.setAttribute("role", "tablist");

  function choose(current) {
    tabs.forEach(function (tab) {
      var selected = tab === current;
      tab.tabIndex = selected ? 0 : -1;
      tab.setAttribute("aria-selected", String(selected));
      tab.classList.toggle("is-on", selected);
      document.getElementById(tab.hash.slice(1)).hidden = !selected;
    });
    document.getElementById("cast").hidden = current.hash === "#solo";
    document.getElementById("private").hidden = current.hash !== "#solo";
  }

  tabs.forEach(function (tab, index) {
    var panel = document.getElementById(tab.hash.slice(1));
    panel.setAttribute("role", "tabpanel");
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", panel.id);
    tab.addEventListener("click", function (event) {
      event.preventDefault();
      choose(tab);
    });
    tab.addEventListener("keydown", function (event) {
      var next;
      switch (event.key) {
        case "ArrowRight": next = (index + 1) % tabs.length; break;
        case "ArrowLeft": next = (index + tabs.length - 1) % tabs.length; break;
        case "Home": next = 0; break;
        case "End": next = tabs.length - 1; break;
        case " ": next = index; break;
        default: return;
      }
      event.preventDefault();
      choose(tabs[next]);
      tabs[next].focus();
    });
  });
  choose(tabs[0]);

  var feedback = document.getElementById("feedback");
  var timer;
  async function copy(code) {
    var copied = false;
    try {
      await navigator.clipboard.writeText(code.textContent);
      copied = true;
    } catch (error) {
      // AstrBot 沙盒可能禁用剪贴板。保留选区，方便长按或按 Ctrl+C。
      var selection = window.getSelection();
      selection.selectAllChildren(code);
      try { copied = document.execCommand("copy"); } catch (blocked) { /* 手动复制 */ }
      if (copied) selection.removeAllRanges();
    }
    clearTimeout(timer);
    feedback.textContent = copied ? "已复制，去聊天框粘贴吧" : "已选中文字，请手动复制";
    timer = setTimeout(function () { feedback.textContent = ""; }, 2400);
  }

  document.querySelectorAll("code").forEach(function (code) {
    var button = document.createElement("button");
    var primary = code.parentElement.classList.contains("slip");
    button.type = "button";
    button.className = primary ? "sb-btn is-go" : "sb-link";
    button.textContent = primary ? "复制这句" : "复制";
    button.setAttribute("aria-label", "复制 " + code.textContent);
    button.addEventListener("click", function () { copy(code); });
    code.after(button);
  });
}());
