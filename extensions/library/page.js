(function () {
  "use strict";

  var pages = window.StarboardPages = window.StarboardPages || {};

  function guideButton(ui, section) {
    var el = ui.el;
    async function open() {
      var back = el("button.sb-btn.is-sm", {
        type: "button", text: "返回禁书库", on: { click: function () { dialog.close(); } }
      });
      var bar = el("div", { style: "display:flex;align-items:center;justify-content:space-between;padding:8px 12px" }, back);
      var body = el("div", { style: "flex:1;min-height:0", role: "status", text: "正在打开说明书…" });
      var dialog = el("dialog.sb-dialog", {
        "aria-label": "朝露公馆说明书", style: "max-width:1120px;padding:0;overflow:hidden",
        on: { close: function () { dialog.remove(); } }
      }, el("div", { style: "display:flex;flex-direction:column;height:90vh" }, [bar, body]));
      section.appendChild(dialog);
      dialog.showModal();
      try {
        var result = await ui.request({ guide: true });
        if (!dialog.open || !dialog.isConnected) return;
        // 阅读和下载使用同一份静态页面，独立于面板的主题和小说试读内容。
        ui.fill(body, el("iframe", {
          title: "朝露公馆说明书", sandbox: "allow-scripts", srcdoc: result.guide,
          style: "display:block;border:0;width:100%;height:100%"
        }));
        var file = new Blob([result.guide], { type: "text/html;charset=utf-8" });
        var url = URL.createObjectURL(file);
        bar.appendChild(el("a.sb-link", { text: "下载离线版", download: "朝露公馆说明书.html", href: url }));
        dialog.addEventListener("close", function () { URL.revokeObjectURL(url); });
      } catch (err) {
        body.textContent = err.message;
      }
    }
    return el("button.sb-link", {
      type: "button", text: "朝露公馆说明书", "aria-haspopup": "dialog", on: { click: open }
    });
  }

  pages.library = async function (ui) {
    var el = ui.el, fill = ui.fill, root = ui.root;
    var section = el("div.pg-panel");
    fill(root, section);
    var library = await ui.request({});
    var counts = [
      ["收录小说", "Books", library.books],
      ["正文片段", "Passages", library.passages],
      ["对白候选", "Dialogue", library.dialogue],
      ["跳过文件", "Skipped", library.skipped]
    ];
    var header = el("section.sb-hero.is-slim", null, [
      el("div.sb-hero-title", null, [
        el("h1", { text: "禁书库" }),
        el("p", null, ["茵蒂克丝 · 魔法禁书目录", el("i.sb-en", { text: "Index" })])
      ]),
      el("div.sb-sec-head", null, [
        el("h2", { text: "本地书目" }), el("i.sb-en", { text: "Library" }), el("span.sb-sec-rule"),
        guideButton(ui, section)
      ]),
      el("ul.sb-stats", null, counts.map(function (item, i) {
        return el(i === 3 ? "li.is-end" : "li", { style: "--w:3;--share:1" }, [
          el("b", { text: item[0] }), el("i.sb-en", { text: item[1] }),
          el("span.sb-num", { "data-digits": item[2], text: item[2] })
        ]);
      }))
    ]);
    if (!library.passages) {
      fill(section, [header, el("p.sb-note", { text: "将 TXT 放入「本地小说目录」，重载插件后再来查看。" })]);
      return;
    }
    var input = el("input.sb-input", {
      type: "search", maxlength: 160, required: true, placeholder: "例如，烟花大会散场以后"
    });
    var output = el("div.pg-stack", { "aria-live": "polite" });
    var queryNumber = 0;
    async function preview(event) {
      event.preventDefault();
      var query = input.value.trim(), current = ++queryNumber;
      if (!query) { fill(output, []); return; }
      try {
        var result = await ui.request({ query: query });
        if (current !== queryNumber) return;
        fill(output, result.sample.split(/\n\n(?=【)/).map(function (passage) {
          var lines = passage.split("\n");
          return el("section.sb-sec", null, [
            el("div.sb-sec-head", null, [
              el("h2", { text: lines.shift().replace(/[【】]/g, "") }), el("span.sb-sec-rule")
            ]),
            el("p", { text: lines.join("\n"), style: "white-space:pre-wrap;overflow-wrap:anywhere" })
          ]);
        }));
      } catch (err) {
        if (current === queryNumber) fill(output, el("p.sb-note", { text: err.message }));
      }
    }
    fill(section, [
      header,
      el("form.sb-toolbar", { on: { submit: preview } }, [
        el("label.sb-label.is-grow", null, ["试一个场景", input]),
        el("div.sb-toolbar-end", null, el("button.sb-btn.is-go", { type: "submit" }, el("span", { text: "查找片段" })))
      ]),
      el("p.sb-note", { text: "按朝露公馆的选段方式试读，查询仅在本地执行。更新书目后重载插件。" }),
      output
    ]);
  };
}());
