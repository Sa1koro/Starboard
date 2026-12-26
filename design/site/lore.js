/* 星图 · 在浏览器里查设定库
   官网上的试用页没有后端。这个文件把插件查设定库的那一套照原样搬到浏览器里：
     xiaohui/lore_db.py   认名字、给片段排先后（_titles、_rank、_story_scores、_diverse_hits）
     xiaohui/panel.py     星图那一页问的五件事（overview、entries、entry、aliases、probe）
   数据由 tools/site_build.py 从 data/strinova_lore.sqlite3 导出。词表（哪些词算提到了技能、剧情……）
   和别名的先后也是从 Python 那边导出来的，这里不另抄一份；手写的只有算法和几条正则。

   两边查出来必须一样。tests/test_site_lore.py 拿同一批句子在两边各查一遍来对，
   所以改了 Python 那边的规则，这里要跟着改，不然测试会拦下来。

   和 Python 有意不同的只有一处：数字只认半角和全角的 0 到 9，别的文字里的数字不认。
   不碰页面，Node 里也能用（测试就是这么跑的）。 */
(function (root) {
  "use strict";

  /* ───────── 小工具：Python 和 SQLite 怎么算，这里就怎么算 ───────── */

  function dict() { return Object.create(null); }
  function setOf(list) { var o = dict(); list.forEach(function (x) { o[x] = true; }); return o; }
  function has(text, piece) { return text.indexOf(piece) >= 0; }
  function any(list, text) { for (var i = 0; i < list.length; i++) if (has(text, list[i])) return true; return false; }
  function count(list, text) { var n = 0, i; for (i = 0; i < list.length; i++) if (has(text, list[i])) n++; return n; }
  function swap(text, piece, to) { return piece ? text.split(piece).join(to) : text; }   // str.replace：全部换掉
  function lower(s) { return s.toLowerCase(); }                          // Python 的 str.lower()
  function lowerAscii(s) { return s.replace(/[A-Z]+/g, lower); }         // SQLite 的 lower() 和 LIKE 只管英文字母
  // 字数按字算。JS 的 length 把生僻字和表情算成两个
  function size(s) { return /[\ud800-\udfff]/.test(s) ? s.replace(/[\ud800-\udbff][\udc00-\udfff]/g, "_").length : s.length; }
  function unique(list) {
    var seen = dict(), out = [];
    list.forEach(function (x) { if (!seen[x]) { seen[x] = true; out.push(x); } });
    return out;
  }
  // 排序要稳：分不出先后的，保持原来的次序。老一点的浏览器自带的排序不保证这一点
  function stable(list, cmp) {
    return list.map(function (v, i) { return [v, i]; })
      .sort(function (a, b) { return cmp(a[0], b[0]) || a[1] - b[1]; })
      .map(function (p) { return p[0]; });
  }
  // SQLite 默认按字的编号排。JS 直接比字符串时，生僻字会排到一部分常用符号前面，这里掰回来
  function byCode(a, b) {
    var i = 0, n = Math.min(a.length, b.length), x, y;
    for (; i < n; i++) if (a.charCodeAt(i) !== b.charCodeAt(i)) break;
    if (i === n) return a.length - b.length;
    x = a.charCodeAt(i); y = b.charCodeAt(i);
    if (x >= 0xd800) x += x <= 0xdfff ? 0x2000 : -0x800;
    if (y >= 0xd800) y += y <= 0xdfff ? 0x2000 : -0x800;
    return x - y;
  }
  // Python 眼里的空白（str.strip 和正则的 \s 用的是同一批）
  var SP = "[\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]";
  var EDGE = new RegExp("^" + SP + "+|" + SP + "+$", "g");
  function strip(s) { return s.replace(EDGE, ""); }
  // 一段设定去掉头一行的「【分类 | 条目 | 小节】」
  function bodyOf(content) {
    var i = content.indexOf("\n");
    return (i < 0 ? "" : content.slice(i + 1)) || content;
  }

  /* 第几季、第几集。Python 那边的写法是「甲|乙|(?<![a-z])丙」：丙前面紧挨着英文字母就不算。
     这种「往回看」的写法旧版 Safari 不认，整个脚本都会读不了，所以丙单独找，前一个字自己看。 */
  function Pattern(head, tail) {
    this.head = new RegExp(head, "gi");
    this.tail = new RegExp(tail, "gi");
  }
  Pattern.prototype.next = function (text, from) {    // 从 from 往后最靠前的一处；同一个位置上甲乙先于丙
    var a, b, at = from;
    this.head.lastIndex = from;
    a = this.head.exec(text);
    for (;;) {
      this.tail.lastIndex = at;
      b = this.tail.exec(text);
      if (!b || !/[a-z]/i.test(text.charAt(b.index - 1))) break;
      at = b.index + 1;
    }
    if (a && b) return b.index < a.index ? b : a;
    return a || b;
  };
  Pattern.prototype.blank = function (text) {         // 相当于 re.sub(" ", text)
    var out = "", at = 0, m;
    while ((m = this.next(text, at))) {
      out += text.slice(at, m.index) + " ";
      at = m.index + m[0].length;
    }
    return out + text.slice(at);
  };
  var DIGIT = "[0-9０-９]";
  var NUM = "([一二三四五六七八九十]|" + DIGIT + "{1,2})";
  var SEASON = new Pattern("第" + SP + "*" + NUM + SP + "*赛?季|" + NUM + SP + "*赛季", "s" + SP + "*" + NUM);
  var EPISODE = new Pattern("第" + SP + "*" + NUM + SP + "*[集话]", "ep\\.?" + SP + "*" + NUM);
  var TOKEN = new RegExp(DIGIT + "+区|[\\u4e00-\\u9fff]{2,}|[A-Za-z0-9_.\\-]+", "g");
  var CN = "零一二三四五六七八九十";
  function number(pattern, text) {
    var m = pattern.next(text, 0), v = "", i;
    if (!m) return null;
    for (i = 1; i < m.length && !v; i++) v = m[i] || "";
    if (!/^[0-9０-９]+$/.test(v)) return CN.indexOf(v);
    return parseInt(v.replace(/[０-９]/g, function (d) { return String(d.charCodeAt(0) - 0xff10); }), 10);
  }

  // 一句话拆成要找的词：先整词，长的中文词再拆成两三个字一截，最多 40 个。anchors 里的名字先拿掉，免得把名字的碎片也算进去
  function searchTerms(query, anchors) {
    var list = [], seen = dict(), tokens, i, j, t;
    function add(term) { if (!seen[term]) { seen[term] = true; list.push(term); } }
    stable(anchors || [], function (a, b) { return size(b) - size(a); }).forEach(function (name) { query = swap(query, name, " "); });
    tokens = lower(query).match(TOKEN) || [];
    tokens.forEach(add);
    for (i = 0; i < tokens.length; i++) {
      t = tokens[i];
      if (t.charAt(0) >= "\u4e00" && t.charAt(0) <= "\u9fff" && t.length > 3) {
        for (j = 0; j < t.length - 1; j++) {
          add(t.slice(j, j + 3));
          add(t.slice(j, j + 2));
          if (list.length >= 40) break;
        }
      }
    }
    return list.slice(0, 40);
  }
  // SQLite 的 LIKE '%词%'：不分英文大小写，_ 当成任意一个字。词已经是小写的，拿去比的那一边要先过 lowerAscii
  function liker(term) {
    if (!has(term, "_")) return function (text) { return has(text, term); };
    var re = new RegExp(term.replace(/\./g, "\\.").replace(/_/g, "[\\s\\S]"), "u");
    return function (text) { return re.test(text); };
  }

  // 后端答不了的时候抛的是 ValueError，页面上看到的是 {ok: false, error}
  function Fault(message) { this.message = message; }
  function own(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
  function intOf(body, key, fallback, lo, hi) {
    var v = own(body, key) ? body[key] : fallback;
    if (typeof v !== "number" || Math.floor(v) !== v || !(lo <= v && v <= hi)) throw new Fault("数字超出范围");
    return v;
  }
  function textOf(body, key, limit) {
    var v = own(body, key) ? body[key] : "";
    if (typeof v !== "string" || size(v) > limit) throw new Fault(key + " 最多 " + limit + " 字");
    return strip(v);
  }

  /* ───────── 打开一份设定库 ───────── */

  function open(data) {
    var cues = data.cues, limits = data.limits, NOTES = data.notes, SHARE = cues.share;
    var SELF = setOf(cues.self_names);
    var characters = setOf(data.characters), skills = data.skills;
    var playerPages = setOf(cues.player_pages), noise = new RegExp(cues.alias_noise, "g");
    var shortAwakening = new RegExp(cues.awakening_short);
    var seasons = data.seasons, episodes = dict(), storyKinds = setOf(cues.story_categories);
    var chunks = data.chunks.map(function (r) {
      return {
        id: r[0], title: r[1], category: r[2], section: r[3], priority: r[4], content: r[5],
        low: lower(r[5]), lowTitle: lower(r[1]), lowSection: lower(r[3]),                 // 打分用
        t: lowerAscii(r[1]), s: lowerAscii(r[3]), c: lowerAscii(r[5])                     // LIKE 用
      };
    });
    var byId = dict();
    chunks.forEach(function (c) { byId[c.id] = c; });
    // 只有讲故事的那几类页面，问剧情时在这里面找。SQLite 自带的分词认不出没有空格的中文
    var passages = chunks.filter(function (c) { return storyKinds[c.category]; });
    Object.keys(data.episodes).forEach(function (id) { episodes[id] = setOf(data.episodes[id]); });
    // 认名字的两张表，次序和 Python 里那两个字典一样。强的先按长短排：长名字先认，免得里头的半截被当成另一个角色
    var strong = data.strong.map(function (e) { return { alias: e[0], key: lower(e[0]), targets: e[1], n: size(e[0]), ascii: /^[\x00-\x7f]*$/.test(lower(e[0])) }; });
    var weak = data.weak.map(function (e) { return { alias: e[0], targets: e[1] }; });
    var longFirst = stable(strong, function (a, b) { return b.n - a.n; });
    // 条目：一个名字在一个分类里算一条，已经按段数从多到少排好
    var pages = data.pages.map(function (p) { return { title: p[0], category: p[1], chunks: p[2] }; });
    var aliasRows = stable(data.aliases.map(function (a) { return { alias: a[0], target: a[1], strong: !!a[2] }; }), function (a, b) {
      return (b.strong - a.strong) || byCode(a.alias, b.alias) || byCode(a.target, b.target);
    });

    /* ── lore_db.py ── */

    function standsAlone(text, key) {                 // 英文名要是夹在别的英文字母中间，不算
      var at = text.indexOf(key);
      for (; at >= 0; at = text.indexOf(key, at + 1)) {
        if (!/[a-z]/.test(text.charAt(at - 1)) && !/[a-z]/.test(text.charAt(at + key.length))) return true;
      }
      return false;
    }
    // 这句话提到了哪些条目。tool：她自己去翻的时候，默认这句话就是在问游戏
    function titlesOf(text, tool) {
      if (!text) return [];
      var remaining = lower(text), clean = remaining.replace(noise, " ");
      var game = !!tool || any(cues.game, clean), season = number(SEASON, remaining);
      var shortAwake = shortAwakening.test(clean);
      var selfCue = game || shortAwake || (season !== null && has(text, "季")) || any(cues.self_lore, clean);
      var matched = [], titles;
      longFirst.forEach(function (e) {
        if (!has(remaining, e.key) || (SELF[e.alias] && !selfCue)) return;
        if (e.ascii && !standsAlone(remaining, e.key)) return;
        remaining = swap(remaining, e.key, " ");
        matched = matched.concat(e.targets);
        if (!SELF[e.alias] || e.alias === "星绘") game = true;
      });
      if (game || shortAwake || any(cues.role_questions, clean)) {
        remaining = remaining.replace(noise, " ");
        weak.forEach(function (e) {
          if (has(remaining, e.alias) && (game || e.targets.some(function (t) { return characters[t]; }))) {
            matched = matched.concat(e.targets);
          }
        });
      }
      if (!matched.length && season !== null && own(seasons, season) && (game || has(text, "赛季剧情") || EPISODE.next(text, 0))) matched.push(seasons[season]);
      titles = unique(matched);
      if (titles.length > 6) {
        // 相关的笔记多了，别把另一个被点到名字的角色挤出去
        titles = stable(titles, function (a, b) {
          return ((characters[a] || playerPages[a] ? 0 : 1) - (characters[b] || playerPages[b] ? 0 : 1))
            || ((has(text, a) ? 0 : 1) - (has(text, b) ? 0 : 1));
        });
      }
      return titles.slice(0, 6);
    }

    function byScore(a, b) { return (b.score - a.score) || (a.id - b.id); }
    // 挑片段：给别的条目留位置，同一页挨着的段落不排除；看过的、分数太低的、换了个页面名的同一段，都不要
    function diverse(scored, limit, maxChars, exclude, share) {
      var counts = dict(), seen = dict(), ranked = [], hits = [], used = 0, best = 0, i, row, text, n;
      for (i = 0; i < scored.length; i++) if (!i || scored[i].score > best) best = scored[i].score;
      scored = stable(scored, byScore);
      for (i = 0; i < scored.length; i++) {
        row = scored[i];
        text = bodyOf(row.content);
        if (seen[text] || !(best <= 0 || row.score >= best * share)) continue;
        seen[text] = true;
        n = counts[row.title] || 0;
        ranked.push({ score: row.score - 3 * n, id: row.id, content: row.content });
        counts[row.title] = n + 1;
      }
      ranked = stable(ranked, byScore);
      for (i = 0; i < ranked.length && hits.length < limit; i++) {
        row = ranked[i];
        n = size(row.content);
        // 排在后面的短片段也许还放得下。最好的那一段总是整段留着
        if (exclude[row.id] || (maxChars && hits.length && used + n > maxChars)) continue;
        hits.push([row.id, row.content]);
        used += n;
      }
      return hits;
    }

    function storyScores(query, anchors, season, episode, inpatient) {
      var sky, terms, scored = [];
      query = EPISODE.blank(SEASON.blank(query));
      // 「你们那儿」说的是哪，只在问住院、治疗的时候才当成星庇所
      if (inpatient) query = query.replace(/你们?(?:家|那[里儿边]?|这[里儿边])/g, " 星庇所 ");
      // 问话里常见的这几个词到处都是，不拿掉会盖过少见的名字
      query = query.replace(/为?什么|怎么|发生|有没有|是不是|[了过]吗|剧情|故事/g, " ");
      sky = any(["观星", "天文观测", "看星星", "望远镜"], query);
      if (sky) query = swap(query, "楼顶", "屋顶");
      terms = searchTerms(query, anchors);
      passages.forEach(function (row) {
        var coverage, score, i;
        if (season !== null && row.title !== seasons[season]) return;
        if (episode !== null && !(episodes[row.id] && episodes[row.id][episode])) return;
        coverage = count(anchors, row.content);
        if (anchors.length && !coverage) return;
        score = 5 * coverage;
        for (i = 0; i < terms.length; i++) if (has(row.low, terms[i])) score += Math.min(terms[i].length, 4);
        // 地名常常比对话里零星提到的一件事出现得多
        if (sky) score += 6 * count(["观星", "天文观测", "看星星", "屋顶"], row.low);
        if (inpatient) score += 3 * count(cues.care, row.low);
        if (!(score || season || episode)) return;
        if (row.category === "赛季剧情") score += 2;
        else if (!inpatient && anchors.some(function (name) { return row.title.indexOf(name) === 0 || has(row.title, "/" + name); })) score += 3;
        scored.push({ score: score, id: row.id, title: row.title, content: row.content });
      });
      return scored;
    }

    function rank(titles, query, limit, maxChars, exclude, tool) {
      if (limit <= 0) return [];
      var season = number(SEASON, query), episode = number(EPISODE, query);
      var named = skills.filter(function (name) { return has(query, name); });
      var inpatient = any(cues.inpatient, query);
      var actors = unique(titles.filter(function (t) { return characters[t]; }).map(function (t) { return t.split("·")[0]; }));
      var player = titles.some(function (t) { return playerPages[t]; });
      var topics = unique(titles.filter(function (t) { return !characters[t] && !playerPages[t] && has(query, t); }));
      var explicit = season !== null || episode !== null;
      var crowd = unique(actors.filter(function (a) { return !SELF[a]; }).concat(topics));
      var storyQuery = player && actors.length <= 1 ? swap(query, "关系", "") : query;
      var event = inpatient || (topics.length > 0 && crowd.length > 1) || any(cues.story, storyQuery);
      var skillQuery = query.replace(noise, " ");
      var shortAwake = actors.length > 0 && shortAwakening.test(skillQuery);
      var skill = shortAwake || any(cues.skill, skillQuery) || (named.length > 0 && !event);
      var narrow = skill && actors.length > 0;        // 点了角色名问技能：只看这个角色的页面
      var scored, terms, order, likes, kinds, headings, awakening;
      if ((event || explicit) && !narrow) {
        scored = storyScores(query, unique(actors.concat(topics)), season, episode, inpatient);
        // 点名要某一集的人要的是整集，不只是最好的那一段
        if (scored.length || explicit) return diverse(scored, limit, maxChars, exclude, explicit ? 0 : SHARE);
      }
      if (player) titles = titles.filter(function (t) { return playerPages[t] || characters[t] || topics.indexOf(t) >= 0; });
      terms = searchTerms(query, skill ? actors : null);
      if (!(titles.length || terms.length)) return [];
      order = dict();
      titles.forEach(function (t, i) { order[t] = i; });
      // 回答前预先带的只看认出来的条目。她自己去翻的时候，正文里随便哪儿出现了这些词都算
      likes = tool && terms.length && !player && !narrow ? terms.map(liker) : [];
      kinds = cues.skill_kinds.filter(function (kind) { return any(kind[1], query); }).map(function (kind) { return kind[0]; });
      headings = kinds.map(function (kind) { return "**" + kind + "·"; }).concat(named.map(function (name) { return "·" + name + "**"; }));
      awakening = shortAwake || has(skillQuery, "觉醒");
      scored = [];
      chunks.forEach(function (c) {
        var hit = c.title in order, score, term, i;
        for (i = 0; !hit && i < likes.length; i++) hit = likes[i](c.t) || likes[i](c.s) || likes[i](c.c);
        if (!hit) return;
        score = 10 - c.priority * 3 - (c.title in order ? order[c.title] : 16) * 0.5;
        if (c.category === cues.player_category) {
          if (!player) return;
          score += narrow ? 6 : 13;
        } else if (c.title === "梗百科" && player && c.section === "编辑编写") {
          score += 9;
        } else if (c.title === "喵言喵语" && player) {
          if (c.section === "概览" || c.section === "注释") return;
          score += 6;
          if (c.section === "说明" || terms.some(function (t) { return t.length >= 3 && has(bodyOf(c.content), t); })) score += 5;
          if (c.section === "对局中") score += 2;
        } else if (c.section === "核心认知" || c.section === "概览" || c.section === "角色") score += 2.5;
        if (c.section === "角色技能") {
          score += 9 * (skill ? 1 : 0) + 3 * count(headings, c.content);
          // 概览那一段几行字就把每个技能都点到了
          if (skill && !(headings.length || awakening) && !has(c.content, "**")) score += 3;
        } else if (awakening && has(c.content, "觉醒1·")) score += shortAwake ? 16 : 11;
        for (i = 0; i < terms.length; i++) {
          term = terms[i];
          if (has(c.lowSection, term)) score += 4;
          else if (has(c.low, term)) score += 1.2;
          if (term === c.lowTitle) score += 3;
        }
        scored.push({ score: score, id: c.id, title: c.title, content: c.content });
      });
      return diverse(scored, limit, maxChars, exclude, SHARE);
    }

    function entityHits(titles, hint, limit, maxChars) {
      return titles.length ? rank(titles, hint, limit, maxChars, dict(), false) : [];
    }
    function searchHits(query, limit, maxChars, exclude) {
      if (!query || !strip(query)) return [];
      return rank(titlesOf(query, true), strip(query), limit, maxChars, exclude || dict(), true);
    }

    /* ── panel.py：星图那一页问的五件事 ── */

    function overview() {
      var per = dict(), names = [], categories, sum = { titles: 0, chunks: 0, notes: 0 };
      pages.forEach(function (p) {
        if (!per[p.category]) { per[p.category] = { name: p.category, chunks: 0, titles: 0 }; names.push(p.category); }
        per[p.category].chunks += p.chunks;
        per[p.category].titles += 1;
      });
      categories = stable(names.map(function (n) { return per[n]; }), function (a, b) { return (b.chunks - a.chunks) || byCode(a.name, b.name); });
      categories.forEach(function (c) {
        sum.titles += c.titles; sum.chunks += c.chunks;
        if (c.name === NOTES) sum.notes += c.titles;
      });
      return {
        stats: { titles: sum.titles, chunks: sum.chunks, aliases: aliasRows.length, strong: aliasRows.filter(function (a) { return a.strong; }).length, notes: sum.notes },
        categories: categories
      };
    }

    function entries(body) {
      var n = intOf(body, "size", 30, 1, 50), offset = (intOf(body, "page", 1, 1, 100000) - 1) * n;
      var category = textOf(body, "category", 40), q = lowerAscii(textOf(body, "q", 60)), called = dict(), found;
      // 群里的叫法也找得到条目，不只是页面名
      if (q) aliasRows.forEach(function (a) { if (has(lowerAscii(a.alias), q)) called[a.target] = true; });
      found = pages.filter(function (p) {
        return (!category || p.category === category) && (!q || has(lowerAscii(p.title), q) || called[p.title]);
      });
      return { total: found.length, items: found.slice(offset, offset + n).map(function (p) { return { title: p.title, category: p.category, chunks: p.chunks }; }) };
    }

    // 库里没有存条目之间的关联。这里照页面名和共用的叫法推
    function related(title, limit) {
      var names = setOf(pages.map(function (p) { return p.title; })), story = "剧情故事/";
      var cast = pages.filter(function (p) { return p.category === "超弦体"; }).map(function (p) { return p.title; });
      var order = ["主条目", "同名页面", "羁绊剧情", "初识剧情", "生日剧情", "相关剧情", "同一个叫法"];
      var kin = dict(), seen = dict(), out = [], stem;
      function owner(name) {                          // 「剧情故事/星绘羁绊剧情《…》」归它开头最长的那个角色名
        var rest = name.slice(story.length), best = "";
        cast.forEach(function (c) { if (rest.indexOf(c) === 0 && size(c) > size(best)) best = c; });
        return best;
      }
      stem = title.indexOf(story) === 0 ? owner(title) : title.split("/")[0];
      if (stem && stem !== title && names[stem]) kin[stem] = "主条目";
      pages.forEach(function (p) {
        var name = p.title, kind;
        if (!stem || kin[name]) return;
        if (name.indexOf(stem + "/") === 0) kin[name] = "同名页面";
        else if (name.indexOf(story) === 0 && owner(name) === stem) {
          kind = /(羁绊|初识|生日)剧情/.exec(name);
          kin[name] = kind ? kind[0] : "相关剧情";
        }
      });
      aliasRows.forEach(function (a) {
        if (a.target !== title) return;
        aliasRows.forEach(function (b) { if (b.alias === a.alias && b.target !== title && !kin[b.target]) kin[b.target] = "同一个叫法"; });
      });
      delete kin[title];
      stable(pages.filter(function (p) { return kin[p.title]; }), function (a, b) { return order.indexOf(kin[a.title]) - order.indexOf(kin[b.title]); }).forEach(function (p) {
        if (seen[p.title]) return;                    // 一个名字可能在两个分类里各有一页，只连段数多的那一页
        seen[p.title] = true;
        out.push({ title: p.title, category: p.category, chunks: p.chunks, kin: kin[p.title] });
      });
      return out.slice(0, limit);
    }

    function entry(body) {
      var title = textOf(body, "title", 120), category = textOf(body, "category", 40), first = null, mine;
      // 从别名表点过来的只知道名字。和查的时候一样，星绘笔记排在前面
      chunks.forEach(function (c) {
        if (c.title !== title) return;
        if (!first || ((c.category !== category) - (first.category !== category) || c.priority - first.priority) < 0) first = c;
      });
      if (!first) throw new Fault("没有这个条目");
      category = first.category;
      mine = chunks.filter(function (c) { return c.title === title && c.category === category; });
      return {
        title: title, category: category, total: mine.length,
        aliases: stable(aliasRows.filter(function (a) { return a.target === title && a.alias !== title; }), function (a, b) { return (b.strong - a.strong) || byCode(a.alias, b.alias); })
          .map(function (a) { return { alias: a.alias, strong: a.strong }; }),
        chunks: mine.map(function (c) {
          var text = bodyOf(c.content);
          return { id: c.id, section: c.section, priority: c.priority, chars: size(text), text: text };
        }),
        related: related(title, 14)
      };
    }

    function aliases(body) {
      var n = intOf(body, "size", 50, 1, 100), offset = (intOf(body, "page", 1, 1, 100000) - 1) * n;
      var q = lowerAscii(textOf(body, "q", 60));
      var found = aliasRows.filter(function (a) { return !q || has(lowerAscii(a.alias), q) || has(lowerAscii(a.target), q); });
      return { total: found.length, items: found.slice(offset, offset + n).map(function (a) { return { alias: a.alias, target: a.target, strong: a.strong }; }) };
    }

    // 一句话会带上什么：照真回答时的那几步走一遍
    function probe(body) {
      var text = textOf(body, "q", 500), low, titles, brought, found, seen = dict();
      if (!text) throw new Fault("先写一句话");
      titles = titlesOf(strip(text + "\n"), false);
      brought = limits.ahead ? entityHits(titles, text + " ", limits.top, limits.chars) : [];
      brought.forEach(function (h) { seen[h[0]] = true; });
      found = searchHits(text, 5, limits.search, seen);
      function shown(hits) {
        return hits.map(function (h) {
          var c = byId[h[0]], t = bodyOf(h[1]);
          return { id: c.id, title: c.title, category: c.category, section: c.section, chars: size(t), text: t };
        });
      }
      low = lower(text);
      return {
        names: titles.map(function (title) {
          // 这句话里指到它的最长的那个叫法。是凭条目名认出来的就留空
          var via = "", kind = true;
          [[strong, true], [weak, false]].some(function (table) {
            table[0].forEach(function (e) {
              if (e.targets.indexOf(title) >= 0 && has(low, lower(e.alias)) && size(e.alias) > size(via)) { via = e.alias; kind = table[1]; }
            });
            return !!via;
          });
          return { alias: via, target: title, strong: kind };
        }),
        ahead: limits.ahead,
        hits: shown(brought),
        limit: { top: limits.top, chars: limits.chars },
        search: shown(found)
      };
    }

    var ROUTE = { overview: overview, entries: entries, entry: entry, aliases: aliases, probe: probe };
    return {
      // 和后端的 lore 接口答的一样：{ok: true, …} 或者 {ok: false, error: "…"}
      ask: function (body) {
        var out;
        if (!body || typeof body !== "object" || Array.isArray(body) || typeof body.action !== "string") return { ok: false, error: "无效请求" };
        if (!own(ROUTE, body.action)) return { ok: false, error: "操作无效" };
        try { out = ROUTE[body.action](body); }
        catch (e) { if (e instanceof Fault) return { ok: false, error: e.message }; throw e; }
        out.ok = true;
        return out;
      },
      // 下面三个给测试用，直接对着 lore_db.py 的三个入口
      titles: function (text) { return titlesOf(strip(text + "\n"), false); },
      entityHits: entityHits,
      searchHits: function (query, limit, maxChars, seen) { return searchHits(query, limit, maxChars, setOf(seen || [])); }
    };
  }

  var api = { open: open };
  if (typeof module === "object" && module && module.exports) module.exports = api;
  else root.StarboardLore = api;
})(typeof window !== "undefined" ? window : this);
