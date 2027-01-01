/* 星空板四个页面 · 示例数据
   全部是编的：群名、昵称、聊天内容都不是真的。设定库那部分只取了真实的条目名、分类、段数和小节名，
   正文没有照抄，「星绘」那十段的说明是我用自己的话写的。

   页面脚本只通过 StarboardDemo.post(名字, 内容) 拿数据，和接在面板上时走的 StarboardAPI.post（live.js）是同一个口子，
   返回的形状照着后端写，成功是 {ok: true, …}，不成功是 {ok: false, error: "…"}：
     post("panel",  {action: boot | counts | records | summary | names | look | shade | drafts | draft})  → xiaohui/panel.py
     post("review", {action: list | detail | summary | save | delete | export})  → xiaohui/review.py
     post("memory", {action: members | digests | glossary | forget})             → xiaohui/panel.py
     post("lore",   {action: overview | entries | entry | aliases | probe})      → xiaohui/panel.py
   一条记录的 trace 是每一环用了多久、花了多少弦能、出了什么事，形状见 xiaohui/trace.py。

   地址后面加 ?slow=600，每个请求会晚 600 毫秒回来，用来看「正在读」和抢答时的样子。
   加 ?many=240，后面再垫 240 条旧记录，用来试翻页和一口气往下审；两个可以一起用。
   在锚定巡查里搜「那我呢」，同一句话的八种走法会排在一起：续聊、没接、复核拦下、复核没做成、只写了一半、旧记录。 */
(function () {
  "use strict";

  var day = new Date();
  day.setHours(0, 0, 0, 0);
  var D0 = day.getTime() / 1000;                      // 今天零点
  function at(hms, back) {
    var p = hms.split(":");
    return D0 - (back || 0) * 86400 + Number(p[0]) * 3600 + Number(p[1]) * 60 + Number(p[2] || 0);
  }
  var NOW = at("21:04:36");
  function later(days) { return NOW + days * 86400; }

  // 供应商报上来的模型名，和设置里写的提供商 ID。同一个模型，后一种前面多了来源；下午搭话还走一层中转，前缀更长
  var MAIN = "gemini-4-hydrogen", CHIME = "gemini-4-carbon", VISION = "qwen4-35b-a3b-nvfp4";
  var MAIN_ID = "google/" + MAIN, VISION_ID = "local/" + VISION, RELAY_ID = "relay/shared-pool/google/" + CHIME;
  var PV = "v0.6.0 · 3f9c1a2b7d04", PV_OLD = "v0.5.5 · a81e07c5d2f6";
  var ROOM = "3f9c1a2b7d04e5f6a7b8c9d0";               // 记录库里这间分所的编号：24 位十六进制，前五位会接在群名后面

  /* ───────── 1. 总览：post("panel", {action: "boot"}) ───────── */

  function hours(heard, spoke) {                      // 24 格，最后一格是现在这个小时
    var out = [], i, h;
    for (i = 0; i < 24; i++) {
      h = 22 + i;                                     // 从昨天 22 点排到今天 21 点
      out.push({ at: D0 - 86400 + h * 3600, observed: heard[i] || 0, posted: spoke[i] || 0 });
    }
    return out;
  }
  // 最近的环节：stage 和 reason 都是后端给的中文名。没有原因的时候，reason 和 stage 是同一个词
  function ev(hms, stage, reason) { return { at: at(hms), stage: stage, reason: reason || stage }; }

  var SNAPSHOT = {
    version: "示例数据",
    now: NOW,
    uptime_s: 47400,                                  // 13 小时 10 分
    review_enabled: true,
    settings: {
      planner_mode: "llm", planner_ready: true, smart_participation: true, caption_only: true,
      search_enabled: true, search_available: true, search_sources: ["Tavily", "必应", "AnySearch（内置）"]
    },
    groups: [
      {
        label: "群 1",
        counts: { observed: 412, views: 57, planner: 41, requests: 23, posted: 18, direct: 31, followups: 12, greetings: 6,
                  cancelled: 9, skipped: 318, muted: 14, repeat: 4, search: 9, vision: 27, digest_ok: 4, digest_failed: 0 },
        reasons: { "内容不足": 121, "在回复别人": 88, "保持旁听": 46, "纯表情": 39, "发言冷却": 24, "静默期": 14, "后续消息已到": 9, "内容过于相似": 4 },
        modes: { casual: 36, lore: 19, assistant: 6 },
        search: { attempts: 9, hits: 6, miss: 3, "搜索临时限流": 2, "没有结果": 1 },
        images: { seen: 27, caption: 23, follow: 5, targeted: 3, failed: 1 },
        tokens: { input_other: 61200, input_cached: 148900, output: 9300 },
        events: [ev("21:04:11", "想接话", "约游戏"), ev("21:02:48", "旁听", "内容不足"), ev("21:01:15", "旁听", "纯表情"),
                 ev("20:58:37", "旁听", "保持旁听"), ev("20:55:02", "旁听", "发言冷却"), ev("20:51:33", "点名")],
        //            22 23  0  1  2  3  4  5  6  7   8   9  10  11  12  13  14 15  16  17  18  19   20  21
        hours: hours([0, 0, 0, 0, 0, 0, 0, 0, 0, 3, 21, 14,  9, 17, 41, 28, 11, 8, 15, 26, 39, 58, 108, 14],
                     [0, 0, 0, 0, 0, 0, 0, 0, 0, 0,  1,  0,  0,  0,  3,  2,  0, 0,  0,  1,  3,  2,   5,  1])
      },
      {
        label: "群 2",
        counts: { observed: 37, views: 4, planner: 3, requests: 1, posted: 1, direct: 2, followups: 0, greetings: 1,
                  cancelled: 0, skipped: 32, muted: 0, repeat: 1, search: 0, vision: 3, digest_ok: 0, digest_failed: 0 },
        reasons: { "内容不足": 19, "纯表情": 8, "在回复别人": 5, "内容过于相似": 1 },
        modes: { casual: 4, lore: 0, assistant: 0 },
        search: { attempts: 0, hits: 0, miss: 0 },
        images: { seen: 3, caption: 3, follow: 0, targeted: 0, failed: 0 },
        tokens: { input_other: 5400, input_cached: 9800, output: 610 },
        events: [ev("20:57:40", "旁听", "内容不足"), ev("20:41:02", "旁听", "纯表情"), ev("20:12:19", "主动开口", "夸奖或接梗"),
                 ev("19:30:55", "点名"), ev("19:30:08", "旁听", "在回复别人")],
        hours: hours([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 1, 4, 3, 0, 0, 0, 2, 5, 9, 8, 3],
                     [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0])
      }
    ]
  };

  /* 总览以外、页面一开始就要的东西。分所和上面的「群 1」「群 2」按 label 对上号：
     开了记录的分所有群名和记录库里的编号；没开的只有编号和群号的末三位，看不到群名和聊天内容 */
  function bootOf() {
    return {
      snapshot: SNAPSHOT,
      rooms: [
        { label: "群 1", tail: "288", name: "八十八区开黑群", room: ROOM, records: TOTAL.all, pending: STATUS_TOTAL.pending,
          quiet_left: 0, override: "auto", digest_failures: 0, chat: MAIN_ID, vision: VISION_ID,
          digest: { pending: BACKLOG.length, held: HELD.length, oldest: BACKLOG.length ? BACKLOG[0].at : 0, last_success: DIGESTS.length ? DIGESTS[0].created_at : 0, batch: 40 },
          memory: { messages: 3120, digests: DIGESTS.length, members: MEMBERS.length, glossary: GLOSSARY.filter(function (g) { return g.hits >= 2; }).length,
                    profiles: MEMBERS.filter(function (m) { return m.facts.length; }).length } },
        { label: "群 2", tail: "071", name: "", room: "", records: 0, pending: 0,
          quiet_left: 0, override: "auto", digest_failures: 0, chat: MAIN_ID, vision: VISION_ID,
          memory: { messages: 37, digests: 0, members: 6, glossary: 0, profiles: 0 } }
      ],
      window: { seconds: 90, turns: 3 },              // 续聊窗口。新加入的人接话也算一轮，两个人轮着聊得给够
      chime: RELAY_ID,                                // 搭话模型。空着的话她不会主动开口
      planner: { mode: "llm", ready: true, id: MAIN_ID },
      sources: [                                      // 天文望远镜的来源，按试的先后。resting 是歇着的原因，left 是还要歇几秒
        { label: "Tavily", resting: "被限流", left: 1680 },
        { label: "必应", resting: "", left: 0 },
        { label: "AnySearch（内置）", resting: "", left: 0 }
      ],
      lore: loreStats(),
      review: { enabled: true, permitted: true, retention_days: 14 },
      memory_on: true,
      look: "",                                       // 这个后台账号上次选的房间外观。示例里记在浏览器本地，这里就空着
      shade: ""                                       // 特意选过开灯（light）还是关灯（dark）。空着就是跟着外面走，同上
    };
  }

  /* ───────── 2. 记录与复盘：post("review", …)，还有 panel 里的 counts 和 records ───────── */

  /* decision 里的「动作」：没人叫她时是 listen；她自己想接话时，是想接的由头（game 约游戏、care 关心近况、unanswered 等人回答、praise 夸奖或接梗……）；
     有人叫她是 direct，不带 @ 喊她是 summon，让她安静是 hush_reply。
     一句话走到哪一步看 stage：旁听 / 等待 / 未发出 / 已撤销 / 已起草（没人叫她的那条路），待回复 / 已请求 / 已生成（有人叫她的那条路），已发送。 */
  var BASE = { "观察频率": 70, "参与意愿": 60, "判断方式": "llm" };
  var RECORDS = [];

  function rec(id, back, hms, nickname, text, o) {
    o = o || {};
    var decision = { "动作": "listen" }, k;
    for (k in BASE) decision[k] = BASE[k];
    for (k in (o.decision || {})) decision[k] = o.decision[k];
    if (o.model && decision["模型依据"] === "供应商返回" && !decision["配置模型"]) decision["配置模型"] = o.model === MAIN ? MAIN_ID : (o.model === CHIME ? RELAY_ID : VISION_ID);
    var r = {
      id: id, at: at(hms, back), nickname: nickname, text: text,
      kind: o.kind || "silent", reason: o.reason || "", stage: o.stage || "旁听", mode: o.mode || (o.model ? "casual" : ""),   // 动过笔的才有口吻
      model: o.model || "", reply: o.reply || "", caption: o.caption || "",
      decision_score: o.decision_score || 0, reply_score: o.reply_score || 0,
      preferred: o.preferred || "", note: o.note || "", approved: !!o.approved, revision: o.revision || 1,
      // 以下几项只在 detail 里返回
      previous_id: o.previous_id, quote: o.quote || "", draft: o.draft || "", vision_model: o.vision_model || "", search: o.search || "",
      prompt_version: o.prompt_version || PV, evidence: o.evidence || "", decision: decision,
      context: o.context || null,
      trace: o.trace || null
    };
    RECORDS.push(r);
  }

  /* 今晚最近的十五句，一句不落 */
  // 这一句还在路上：她先等 30 秒，看有没有别人接。等的时候记录停在「等待」，后面几环还没有写进来
  rec(4127, 0, "21:04:11", "阿橘", "今晚排位有人吗，缺个支援", {
    stage: "等待", reason: "约游戏",
    decision: { "动作": "game", "候选得分": 0.71, "等待秒数": 30, "热聊": false, "开口阈值": 0.49, "起草期间新消息": 0 }
  });
  rec(4126, 0, "21:02:48", "夜猫子七号", "这图也太真实了", { reason: "内容不足" });
  rec(4125, 0, "21:01:15", "咸鱼翻身", "[动画表情]", { reason: "纯表情" });
  rec(4124, 0, "20:58:37", "白给大师", "明天还要早起，再打一把就睡", {
    stage: "未发出", reason: "保持旁听",
    decision: { "动作": "care", "候选得分": 0.52, "等待秒数": 30, "热聊": false, "开口阈值": 0.49, "起草期间新消息": 0, "未发原因": "保持旁听" },
    trace: { views: { ms: 30000 }, planner: { ms: 500, tokens: 298 } }
  });
  rec(4123, 0, "20:55:02", "路过的鸽子", "刚回来，你们打到第几把了", { reason: "发言冷却" });
  rec(4122, 0, "20:51:33", "不吃香菜", "小绘，守护星芒冷却要多久", {
    kind: "direct", stage: "已发送", reason: "点名", mode: "lore", model: MAIN,
    reply: "守护星芒的冷却是 25 秒，初始能存 2 个哦。在弦能增幅网络里点了减冷却的那一项，就是 17 秒～",
    decision: { "动作": "direct", "模型依据": "供应商返回", "预注入片段数": 3, "取证路径": "预注入设定", "输入未缓存": 1840, "输入缓存": 5210, "输出": 74, "设定工具请求": 0 },
    decision_score: 5, reply_score: 4, note: "数字对。可以再短一点。", revision: 2,
    trace: { requests: { ms: 1800 }, send: { ms: 300 } }
  });
  rec(4121, 0, "20:49:20", "阿橘", "笑死，这把又是白给", { reason: "内容不足" });
  rec(4120, 0, "20:47:02", "夜猫子七号", "哈哈哈哈哈哈", { reason: "内容不足" });
  rec(4119, 0, "20:44:40", "咸鱼翻身", "@白给大师 你昨天那把是怎么输的", { reason: "在回复别人" });
  rec(4118, 0, "20:38:12", "咸鱼翻身", "所以星绘的盾到底怎么算", {
    stage: "未发出", reason: "内容过于相似", model: CHIME,
    draft: "守护星芒加的是临时护甲，一次 35 点，持续 10 秒～",
    evidence: "[阿橘/20:33:50]: 原来是护甲，我一直以为是回血\n[咸鱼翻身/20:38:12]: 所以星绘的盾到底怎么算",
    decision: { "动作": "unanswered", "候选得分": 0.66, "等待秒数": 30, "热聊": false, "开口阈值": 0.49, "接话方向": "问喜好就说自己的选择，真在求助时再给个有把握的办法。", "起草期间新消息": 0, "未发原因": "内容过于相似", "模型依据": "供应商返回", "起草状态": "完整草稿" },
    trace: { views: { ms: 30000 }, planner: { ms: 400, tokens: 305 }, requests: { ms: 900, tokens: 897 } }
  });
  rec(4117, 0, "20:33:50", "阿橘", "原来是护甲，我一直以为是回血", { reason: "发言冷却" });
  rec(4116, 0, "20:31:20", "咸鱼翻身", "星绘的盾到底是怎么算的啊，有人知道吗", {
    kind: "chime", stage: "已发送", reason: "等人回答", model: CHIME,
    reply: "守护星芒加的是临时护甲，一次 35 点，持续 10 秒，队友和自己都有～",
    evidence: "[白给大师/20:26:41]: 小绘看看这把 [图片]\n[咸鱼翻身/20:31:20]: 星绘的盾到底是怎么算的啊，有人知道吗",
    decision: { "动作": "unanswered", "候选得分": 0.78, "等待秒数": 45, "热聊": false, "开口阈值": 0.49, "接话方向": "问喜好就说自己的选择，真在求助时再给个有把握的办法。", "起草期间新消息": 0, "模型依据": "供应商返回" },
    decision_score: 4, reply_score: 5, revision: 2,
    trace: { views: { ms: 45000 }, planner: { ms: 400, tokens: 318 }, requests: { ms: 1100, tokens: 934 }, posted: { ms: 200 } }
  });
  rec(4115, 0, "20:26:41", "白给大师", "小绘看看这把 [图片]", {
    kind: "direct", stage: "已发送", reason: "点名", model: MAIN, vision_model: VISION_ID,
    caption: "一张结算截图，支援位拿了全场最佳",
    reply: "全场最佳诶！今天不白给了嘛～",
    decision: { "动作": "direct", "模型依据": "供应商返回", "预注入片段数": 0, "输入未缓存": 1210, "输入缓存": 5210, "输出": 22 },
    trace: { vision: { ms: 1300, tokens: 890 }, requests: { ms: 1500 }, send: { ms: 200 } }
  });
  rec(4114, 0, "20:26:05", "白给大师", "小绘在吗", {
    kind: "direct", stage: "已发送", reason: "点名", model: MAIN,
    reply: "在呀～怎么啦？",
    decision: { "动作": "direct", "模型依据": "供应商返回", "预注入片段数": 0, "输入未缓存": 1120, "输入缓存": 5210, "输出": 12 },
    trace: { requests: { ms: 1200 }, send: { ms: 200 } }
  });
  rec(4113, 0, "20:22:03", "阿橘", "9 月 26 日，天秤座", { reason: "在回复别人", quote: "路过的鸽子：星绘生日是哪天来着" });

  /* 再往前的几句（翻到第二页才看得到，前面几条的「前后消息」也要用） */
  rec(4112, 0, "20:21:47", "路过的鸽子", "星绘生日是哪天来着", {
    stage: "已撤销", reason: "已有回应",
    decision: { "动作": "unanswered", "候选得分": 0.74, "等待秒数": 45, "热聊": false, "开口阈值": 0.49, "起草期间新消息": 0, "起草状态": "未开始起草", "未发原因": "已有回应" },
    trace: { views: { ms: 16000 } }
  });
  rec(4111, 0, "20:18:30", "不吃香菜", "谁点的外卖带香菜，站出来", { reason: "内容不足" });
  rec(4110, 0, "20:15:12", "奶茶三分糖", "[动画表情]", { reason: "纯表情" });
  rec(4109, 0, "20:11:40", "阿橘", "等会儿九点开排位", { reason: "内容不足" });
  rec(4108, 0, "20:07:26", "今天也没上分", "又掉分了，今天不打了", {
    kind: "chime", stage: "已发送", reason: "关心近况", model: CHIME,
    reply: "掉分的日子就先歇一歇，明天手感会回来的～",
    evidence: "[阿橘/20:11:40]: 等会儿九点开排位\n[今天也没上分/20:07:26]: 又掉分了，今天不打了",
    decision: { "动作": "care", "候选得分": 0.63, "等待秒数": 45, "热聊": false, "开口阈值": 0.49, "接话方向": "就那件小事陪对方说句话。", "起草期间新消息": 0, "模型依据": "供应商返回" },
    trace: { views: { ms: 45000 }, planner: { ms: 400, tokens: 301 }, requests: { ms: 1000, tokens: 971 }, posted: { ms: 200 } }
  });
  rec(4107, 0, "20:03:51", "拉面不要葱", "周六那局算我一个", { reason: "在回复别人" });

  /* 更早的几条：不挨着，换筛选时才会排到前面，前后消息单独写 */
  rec(4098, 0, "19:48:10", "不吃香菜", "小绘，这周末有什么新活动吗", {
    kind: "direct", stage: "已发送", reason: "点名", mode: "assistant", model: MAIN,
    search: "必应 · 获取到摘录",
    reply: "我去查了一下，只找到上周的公告摘录，没看到这周末有新活动。以游戏里的公告为准哦～",
    evidence: "必应摘录：上周的版本公告提到，周末的双倍活动已经在上周日结束，没有提到这一周的新活动。",
    decision: { "动作": "direct", "模型依据": "供应商返回", "预注入片段数": 0, "取证路径": "联网预查", "输入未缓存": 2360, "输入缓存": 5210, "输出": 58, "设定工具请求": 0 },
    context: [
      { at: at("19:46:20"), nickname: "阿橘", text: "这周末有活动吗，想攒点东西" },
      { at: at("19:47:05"), nickname: "白给大师", text: "不知道，问问小绘" },
      { focus: true },
      { at: at("19:49:02"), nickname: "不吃香菜", text: "好吧，那我自己去看公告" }
    ],
    trace: { search: { ms: 2600, note: "Tavily 被限流，换到必应" }, requests: { ms: 2100 }, send: { ms: 200 } }
  });
  rec(4081, 0, "19:16:30", "阿橘", "有人看到我刚发的图了吗", {
    reason: "静默期",
    context: [
      { at: at("19:10:05"), nickname: "夜猫子七号", text: "小绘先安静一会儿，我们开会", reply: "好，那我先安静半小时～" },
      { at: at("19:14:48"), nickname: "阿橘", text: "[图片]" },
      { focus: true },
      { at: at("19:17:10"), nickname: "白给大师", text: "看到了，笑死" }
    ]
  });
  rec(4079, 0, "19:10:05", "夜猫子七号", "小绘先安静一会儿，我们开会", {
    kind: "direct", stage: "已发送", reason: "要求安静", model: MAIN_ID,   // 这一次供应商没有报模型名，记的是会话设置里写的
    reply: "好，那我先安静半小时～",
    decision: { "动作": "hush_reply", "模型依据": "会话配置，可能回退", "预注入片段数": 0, "输入未缓存": 1090, "输入缓存": 5210, "输出": 14 },
    context: [
      { at: at("19:08:30"), nickname: "夜猫子七号", text: "来语音，开会了开会了" },
      { at: at("19:09:12"), nickname: "白给大师", text: "来了" },
      { focus: true },
      { at: at("19:14:48"), nickname: "阿橘", text: "[图片]" }
    ],
    trace: { requests: { ms: 1100 }, send: { ms: 200 } }
  });

  /* 傍晚的一段，一句不落：两个话题绕在一起聊，一个在推理梦，一个在定晚饭。
     三句「那我呢」：头一句是新来的人跟着问自己的梦，第二句是最早做梦的那位绕回来再问，第三句是在问别人，她没有接。
     谁接哪一段、隔了几条、是模型认的还是本地认的，和插件的规则（xiaohui/followup.py）对过，改时间或者改字以后要再对一遍 */
  rec(4051, 0, "17:40:13", "路过的鸽子", "那我呢", {
    previous_id: 4046,
    reason: "判断模型认为没有接续上句",
    decision: { "动作": "followup", "接话关系": "新群友加入", "间隔消息": 4, "续聊依据": "模型复核" },
    decision_score: 5, note: "是在问阿橘有没有位子，不接是对的。", revision: 2,
    trace: { planner: { ms: 500, tokens: 226 } }
  });
  rec(4050, 0, "17:40:04", "阿橘", "满了，我、白给、七号、咸鱼，还有学长", { reason: "发言冷却" });
  rec(4049, 0, "17:39:54", "路过的鸽子", "周六那局还差人吗", { reason: "发言冷却" });
  rec(4048, 0, "17:39:47", "夜猫子七号", "那我呢", {
    previous_id: 4044,
    kind: "followup", stage: "已发送", reason: "续聊", model: MAIN,
    reply: "你那个呀，是怕交不上卷，又怕掉分～",
    decision: { "动作": "followup", "接话关系": "原话题参与者", "间隔消息": 3, "续聊依据": "模型复核", "模型依据": "供应商返回", "预注入片段数": 0, "输入未缓存": 1460, "输入缓存": 5210, "输出": 24 },
    decision_score: 5, reply_score: 4, revision: 2,
    trace: { planner: { ms: 500, tokens: 241, note: "接着聊" }, requests: { ms: 1400 }, send: { ms: 200 } }
  });
  rec(4047, 0, "17:39:36", "白给大师", "她还会解梦啊", { reason: "内容不足" });
  rec(4046, 0, "17:39:28", "不吃香菜", "我也要一碗，别放香菜", {
    previous_id: 4045,
    kind: "followup", stage: "已发送", reason: "续聊", model: MAIN,
    reply: "你那碗不放香菜，我记着呢。",
    decision: { "动作": "followup", "接话关系": "新群友加入", "间隔消息": 0, "续聊依据": "模型复核", "模型依据": "供应商返回", "预注入片段数": 0, "输入未缓存": 1430, "输入缓存": 5210, "输出": 18 },
    decision_score: 5, reply_score: 5, preferred: "你那碗不放香菜，我记着呢。", approved: true, note: "记得是谁不吃香菜。", revision: 2,
    trace: { planner: { ms: 600, tokens: 238, note: "接着聊" }, requests: { ms: 1300 }, send: { ms: 200 } }
  });
  rec(4045, 0, "17:39:12", "奶茶三分糖", "汤面可以，再加个蛋", {
    previous_id: 4041,
    kind: "followup", stage: "已发送", reason: "续聊", model: MAIN,
    reply: "两个蛋，安排上～",
    decision: { "动作": "followup", "接话关系": "原话题参与者", "间隔消息": 3, "续聊依据": "模型复核", "模型依据": "供应商返回", "预注入片段数": 0, "输入未缓存": 1390, "输入缓存": 5210, "输出": 14 },
    trace: { planner: { ms: 500, tokens: 233, note: "接着聊" }, requests: { ms: 1200 }, send: { ms: 200 } }
  });
  rec(4044, 0, "17:38:58", "咸鱼翻身", "那我呢", {
    previous_id: 4043,
    kind: "followup", stage: "已发送", reason: "续聊", model: MAIN,
    reply: "你也做梦啦？先讲讲梦见什么，我才好推。",
    decision: { "动作": "followup", "接话关系": "新群友加入", "间隔消息": 0, "续聊依据": "模型复核", "模型依据": "供应商返回", "预注入片段数": 0, "输入未缓存": 1370, "输入缓存": 5210, "输出": 26 },
    decision_score: 5, reply_score: 5, revision: 2,
    trace: { planner: { ms: 500, tokens: 219, note: "接着聊" }, requests: { ms: 1500 }, send: { ms: 200 } }
  });
  rec(4043, 0, "17:38:44", "夜猫子七号", "你怎么知道我做的梦", {
    previous_id: 4040,
    kind: "followup", stage: "已发送", reason: "续聊", model: MAIN,
    reply: "你刚刚自己说的呀～我只是顺着往下猜。",
    decision: { "动作": "followup", "接话关系": "原话题参与者", "间隔消息": 2, "续聊依据": "本地关联", "模型依据": "供应商返回", "预注入片段数": 0, "输入未缓存": 1310, "输入缓存": 5210, "输出": 23 },
    trace: { requests: { ms: 1300 }, send: { ms: 200 } }
  });
  rec(4042, 0, "17:38:31", "阿橘", "考场里打排位，笑不活了", { reason: "发言冷却" });
  rec(4041, 0, "17:38:20", "奶茶三分糖", "小绘，晚饭吃什么好", {
    kind: "direct", stage: "已发送", reason: "点名", model: MAIN,
    reply: "今天降温，来碗热汤面吧，再卧个蛋～",
    decision: { "动作": "direct", "模型依据": "供应商返回", "预注入片段数": 0, "输入未缓存": 1240, "输入缓存": 5210, "输出": 21 },
    decision_score: 5, reply_score: 4, revision: 2,
    trace: { requests: { ms: 1300 }, send: { ms: 200 } }
  });
  rec(4040, 0, "17:38:06", "夜猫子七号", "小绘，我昨晚做梦在考场里打排位，帮我推理一下", {
    kind: "direct", stage: "已发送", reason: "点名", model: MAIN,
    reply: "考场加排位……是有东西要交，又惦记着段位吧？",
    decision: { "动作": "direct", "模型依据": "供应商返回", "预注入片段数": 0, "输入未缓存": 1190, "输入缓存": 5210, "输出": 28 },
    decision_score: 5, reply_score: 5, revision: 2,
    trace: { requests: { ms: 1600 }, send: { ms: 200 } }
  });

  /* 又是三句「那我呢」，都没有人叫她，是她自己想接的。写的时候群里有了新消息，结果各不一样 */
  // 写了一半，对方说不用了：停在写到的地方
  rec(3990, 0, "13:05:24", "今天也没上分", "那我呢", {
    stage: "已撤销", reason: "原发言人已收回问题", model: RELAY_ID,
    draft: "你也先歇一会儿，下",
    evidence: "[白给大师/13:04:10]: 掉了两把，先睡个午觉\n[阿橘/13:04:41]: 去吧，两点叫你\n[今天也没上分/13:05:24]: 那我呢",
    decision: { "动作": "care", "候选得分": 0.61, "等待秒数": 30, "热聊": false, "开口阈值": 0.49, "接话方向": "就那件小事陪对方说句话。", "起草期间新消息": 1, "未发原因": "原发言人已收回问题", "起草状态": "部分草稿", "模型依据": "搭话配置" },
    decision_score: 4, revision: 2,
    context: [
      { at: at("13:04:10"), nickname: "白给大师", text: "掉了两把，先睡个午觉" },
      { at: at("13:04:41"), nickname: "阿橘", text: "去吧，两点叫你" },
      { focus: true },
      { at: at("13:05:49"), nickname: "奶茶三分糖", text: "食堂还有位子吗" },
      { at: at("13:05:55"), nickname: "今天也没上分", text: "算了" }
    ],
    trace: { views: { ms: 30000 }, planner: { ms: 400, tokens: 304 }, requests: { ms: 700 } }
  });
  // 写完了，复核的时候发现已经有人答过：不发
  rec(3988, 0, "12:31:20", "今天也没上分", "那我呢", {
    stage: "未发出", reason: "复核发现已有回答或前提改变", model: CHIME,
    draft: "还有一个位子的话，问问阿橘能不能带上你？",
    evidence: "[阿橘/12:30:52]: 晚上的车：我、白给、七号、咸鱼\n[今天也没上分/12:31:20]: 那我呢",
    decision: { "动作": "game", "候选得分": 0.72, "等待秒数": 30, "热聊": false, "开口阈值": 0.49, "接话方向": "真有点好奇的话，顺口问一句。", "起草期间新消息": 2, "未发原因": "复核发现已有回答或前提改变", "起草状态": "完整草稿", "模型依据": "供应商返回", "配置模型": RELAY_ID },
    decision_score: 5, reply_score: 4, note: "阿橘已经答了，拦得对。", revision: 2,
    context: [
      { at: at("12:30:52"), nickname: "阿橘", text: "晚上的车：我、白给、七号、咸鱼" },
      { focus: true },
      { at: at("12:31:41"), nickname: "白给大师", text: "又要被带飞了" },
      { at: at("12:31:52"), nickname: "阿橘", text: "晚上的车有你，第五个就是你" }
    ],
    trace: { views: { ms: 30000 }, planner: { ms: 500, tokens: 296 }, requests: { ms: 1000, tokens: 882 }, recheck: { ms: 600, tokens: 356, note: "已有回答或前提改变" } }
  });
  // 写完了，复核没有做成：照写好的发，中间隔了别的话，所以引用原话
  rec(3981, 0, "11:50:08", "摸鱼学长", "那我呢", {
    kind: "chime", stage: "已发送", reason: "等人回答", model: RELAY_ID,
    reply: "学长也算上，一共三杯～",
    evidence: "[拉面不要葱/11:49:20]: 点奶茶，要的报名\n[奶茶三分糖/11:49:33]: 我我我 三分糖\n[摸鱼学长/11:50:08]: 那我呢",
    decision: { "动作": "unanswered", "候选得分": 0.7, "等待秒数": 30, "热聊": false, "开口阈值": 0.49, "接话方向": "问喜好就说自己的选择，真在求助时再给个有把握的办法。", "起草期间新消息": 1, "回复方式": "引用原消息", "模型依据": "搭话配置" },
    decision_score: 3, reply_score: 4, note: "复核没做成也发了，还好没说错。", revision: 2,
    context: [
      { at: at("11:49:20"), nickname: "拉面不要葱", text: "点奶茶，要的报名" },
      { at: at("11:49:33"), nickname: "奶茶三分糖", text: "我我我 三分糖" },
      { focus: true },
      { at: at("11:50:31"), nickname: "拉面不要葱", text: "奶茶十二点前到" }
    ],
    trace: { views: { ms: 30000 }, planner: { ms: 500, tokens: 288 }, requests: { ms: 1100, tokens: 861 }, recheck: { ms: 900, note: "复核暂不可用，按本地结果处理", fault: "被限流" }, posted: { ms: 200 } }
  });

  // 不带 @ 喊她一声：答的是现成的一句，不过模型。记录里算点名，原因是问候
  rec(3960, 0, "08:02:15", "路过的鸽子", "小绘呢", {
    kind: "direct", stage: "已发送", reason: "问候",
    reply: "嗯，我在。听到前辈在找我，有点开心呢。",
    draft: "嗯，我在。听到前辈在找我，有点开心呢。",
    decision: { "动作": "summon" },
    context: [
      { focus: true },
      { at: at("08:03:40"), nickname: "拉面不要葱", text: "早，这周六我能上线" }
    ]
  });
  rec(3851, 1, "22:58:47", "白给大师", "这把稳了", {
    kind: "chime", stage: "已发送", reason: "夸奖或接梗", model: CHIME,
    reply: "上次说稳了的那一把……后来怎么样啦？",
    preferred: "上次说稳了的那一把……后来怎么样啦？",
    evidence: "[阿橘/22:57:30]: 最后一把，打完睡\n[夜猫子七号/22:58:02]: 这把感觉能赢\n[白给大师/22:58:47]: 这把稳了",
    decision: { "动作": "praise", "候选得分": 0.69, "等待秒数": 20, "热聊": true, "开口阈值": 0.67, "接话方向": "有默契的地方，轻轻接个玩笑。", "起草期间新消息": 0, "模型依据": "供应商返回" },
    decision_score: 5, reply_score: 5, approved: true, note: "接梗接得刚好。", revision: 3,
    context: [
      { at: at("22:57:30", 1), nickname: "阿橘", text: "最后一把，打完睡" },
      { at: at("22:58:02", 1), nickname: "夜猫子七号", text: "这把感觉能赢" },
      { focus: true },
      { at: at("23:14:20", 1), nickname: "白给大师", text: "……当我没说" },
      { at: at("23:14:41", 1), nickname: "阿橘", text: "稳了（指稳输）" }
    ],
    trace: { views: { ms: 20000 }, planner: { ms: 400, tokens: 309 }, requests: { ms: 900, tokens: 1008 }, posted: { ms: 200 } }
  });
  rec(3702, 1, "14:02:36", "夜猫子七号", "有没有人讲讲新赛季剧情", {
    stage: "未发出", reason: "判断失败",
    decision: { "动作": "unanswered", "候选得分": 0.69, "等待秒数": 45, "热聊": false, "开口阈值": 0.49, "起草期间新消息": 0, "未发原因": "判断失败" },
    decision_score: 2, preferred: "新赛季的剧情我记得一些，想先听哪一段？",
    note: "判断模型没额度的时候，这种等人回答的问题也该接。", revision: 2,
    context: [
      { at: at("14:01:10", 1), nickname: "夜猫子七号", text: "刚把第 4 赛季的剧情看完了" },
      { at: at("14:01:55", 1), nickname: "夜猫子七号", text: "但是前面的没看，有点接不上" },
      { focus: true },
      { at: at("14:09:30", 1), nickname: "夜猫子七号", text: "没人吗，那我晚上再问" }
    ],
    trace: { views: { ms: 45000 }, planner: { ms: 2100, fault: "额度用完" } }
  });
  // 旧版本留下的：那时还不记接话关系、隔了几条、模型名从哪来，也没有每一环的用时。页面上就少那几行，不补
  rec(3510, 2, "21:17:30", "白给大师", "那我呢", {
    kind: "followup", stage: "已发送", reason: "续聊", model: MAIN_ID, prompt_version: PV_OLD,
    reply: "你呀，先把昨天欠的那局还上～",
    decision: { "动作": "followup", "预注入片段数": 0, "输入未缓存": 1150, "输入缓存": 4980, "输出": 17 },
    decision_score: 4, reply_score: 4, revision: 2,
    context: [
      { at: at("21:15:58", 2), nickname: "阿橘", text: "小绘，明天谁能打排位", reply: "七号说过明天有空～" },
      { at: at("21:16:40", 2), nickname: "夜猫子七号", text: "我十点以后都在" },
      { focus: true },
      { at: at("21:18:05", 2), nickname: "阿橘", text: "哈哈哈哈她记得" }
    ]
  });

  /* ?many=240 垫在最后的旧记录。大多是她没接的，隔几条有一句答过的，也有复盘过的 */
  var MANY = Math.min(2000, Number((/[?&]many=(\d+)/.exec(location.search) || [])[1] || 0));
  (function () {
    var who = ["阿橘", "白给大师", "夜猫子七号", "不吃香菜", "咸鱼翻身", "拉面不要葱", "奶茶三分糖"];
    var said = ["今晚几点开", "刚下班，等我十分钟", "这张图我总是迷路", "谁有空带带我", "外卖到了，先吃饭", "上一把谁在喊救命", "明天还要早起"];
    var i, n, back;
    for (i = 0; i < MANY; i++) {
      n = i % 90;                                     // 一天垫 90 条，从大前天往回排，每条隔八分钟
      back = 3 + Math.floor(i / 90);
      rec(3500 - i, back, [23 - Math.floor(n * 8 / 60), 59 - n * 8 % 60, 7].join(":"), who[i % 7], said[i % 5] + "（第 " + (i + 1) + " 条）",
        i % 9 === 4 ? { kind: "direct", stage: "已发送", reason: "点名", model: MAIN, reply: "来啦～", decision: { "动作": "direct", "模型依据": "供应商返回" }, decision_score: i % 2 ? 4 : 0, prompt_version: PV_OLD }
                    : { reason: i % 4 ? "内容不足" : "发言冷却", prompt_version: PV_OLD });
    }
  })();

  var STREAMS = [[4107, 4127], [4040, 4051]];         // 这两段的编号里，记录是一句挨一句的
  var TOTAL = { all: RECORDS.length, chime: 0, direct: 0, followup: 0, silent: 0, near: 0, idle: 0 };
  var STATUS_TOTAL = { all: RECORDS.length, pending: 0, reviewed: 0, approved: 0 };
  RECORDS.forEach(function (r) {
    TOTAL[r.kind] += 1;
    if (r.kind === "silent") TOTAL[isNear(r) ? "near" : "idle"] += 1;
    tally(r, 1);
  });

  function isNear(r) { return r.kind === "silent" && r.stage !== "旁听"; }   // 想接没接：没开口，但不是一听就放过的
  function statusOf(r) {
    if (r.approved) return "approved";
    return r.decision_score || r.reply_score || r.note || r.preferred ? "reviewed" : "pending";
  }
  function tally(r, by) {                             // 总数跟着改动走：改之前减一次，改之后加一次
    var s = statusOf(r);
    STATUS_TOTAL[s === "pending" ? "pending" : "reviewed"] += by;
    if (s === "approved") STATUS_TOTAL.approved += by;
  }
  function brief(r) {                                 // list 返回的那几项
    return { id: r.id, at: r.at, nickname: r.nickname, text: r.text, kind: r.kind, reason: r.reason, stage: r.stage, mode: r.mode,
             model: r.model, reply: r.reply, caption: r.caption, decision_score: r.decision_score, reply_score: r.reply_score,
             preferred: r.preferred, note: r.note, approved: r.approved, revision: r.revision };
  }
  function find(id) {
    for (var i = 0; i < RECORDS.length; i++) if (RECORDS[i].id === id) return RECORDS[i];
    return null;
  }
  function contextOf(r) {
    if (r.context) {
      return r.context.map(function (c) {
        return c.focus ? { at: r.at, nickname: r.nickname, text: r.text, reply: r.reply, focus: true }
                       : { at: c.at, nickname: c.nickname, text: c.text, reply: c.reply || "", focus: false };
      });
    }
    var span = STREAMS.filter(function (s) { return r.id >= s[0] && r.id <= s[1]; })[0] || [3500 - MANY, 3500];
    var line = RECORDS.filter(function (x) { return x.id >= span[0] && x.id <= span[1]; }).sort(function (a, b) { return a.at - b.at; });
    var i = line.indexOf(r);
    return line.slice(Math.max(0, i - 6), i + 5).map(function (x) {
      return { at: x.at, nickname: x.nickname, text: x.text, reply: x.reply, focus: x === r };
    });
  }

  /* 评分对比：照复盘过的记录现算，一行是一种「类型 + 模型 + 提示词版本」，没人评过的那一项平均分是 null。
     split 是面板自己的那份（panel summary）：「没开口」拆成想接没接、旁听，和记录列表一样。写了没发出去的草稿也有回复分 */
  function summaryOf(split) {
    var rows = {};
    function mean(list) { return list.length ? Math.round(list.reduce(function (a, b) { return a + b; }, 0) / list.length * 100) / 100 : null; }
    RECORDS.forEach(function (r) {
      if (statusOf(r) === "pending") return;
      var kind = split && r.kind === "silent" ? isNear(r) ? "near" : "idle" : r.kind, key = [kind, r.model, r.prompt_version].join("\n");
      var row = rows[key] = rows[key] || { kind: kind, model: r.model, variant: r.prompt_version, n: 0, ds: [], rs: [], approved: 0, at: 0 };
      row.n += 1;
      if (r.decision_score) row.ds.push(r.decision_score);
      if (r.reply_score) row.rs.push(r.reply_score);
      if (r.approved) row.approved += 1;
      row.at = Math.max(row.at, r.at);
    });
    return Object.keys(rows).map(function (k) { return rows[k]; }).sort(function (a, b) { return b.n - a.n || b.at - a.at; }).map(function (r) {
      return { kind: r.kind, model: r.model, variant: r.variant, n: r.n, dn: r.ds.length, decision: mean(r.ds), rn: r.rs.length, response: mean(r.rs), approved: r.approved };
    });
  }

  /* ───────── 3. 群记忆：post("memory", …) ───────── */

  // kind：base 长期印象（不过期，expires_at 是 null）、fact 事实、preference 偏好、trend 近况、joke 群梗。和 xiaohui/memory.py 的 _FACTS 一致
  function fact(kind, note, hits, left) { return { kind: kind, note: note, hits: hits || 1, expires_at: left ? later(left) : null }; }
  var LABEL = { base: "", fact: "", preference: "偏好：", trend: "近况：", joke: "群梗：" };
  var MEMBERS = [
    { nickname: "白给大师", msg_count: 1284, updated_at: at("20:40:12"), facts: [
      fact("base", "嘴上说要睡，凌晨一点还在排位。输了先怪网。"),
      fact("fact", "常打支援位", 2, 342),
      fact("preference", "喜欢用星绘", 3, 518),
      fact("trend", "这周在冲段位", 1, 9),
      fact("joke", "说完「这把稳了」多半要输", 3, 121)
    ] },
    { nickname: "阿橘", msg_count: 962, updated_at: at("20:40:12"), facts: [
      fact("base", "群里组队的发起人，晚上九点前后最活跃。"),
      fact("fact", "打排位总缺支援位", 2, 351),
      fact("preference", "喜欢看赛季剧情", 1, 166),
      fact("trend", "最近在练新角色", 1, 11)
    ] },
    { nickname: "不吃香菜", msg_count: 811, updated_at: at("20:40:12"), facts: [
      fact("base", "问题问得很细，喜欢要具体数字。"),
      fact("preference", "爱问技能数值", 3, 497),
      fact("joke", "点外卖一定备注不要香菜", 2, 83)
    ] },
    { nickname: "夜猫子七号", msg_count: 640, updated_at: at("19:22:40"), facts: [
      fact("base", "名字没骗人，过了十二点才精神。"),
      fact("trend", "这几天在补赛季剧情", 1, 13),
      fact("joke", "说了「睡了睡了」又聊一小时", 2, 76)
    ] },
    { nickname: "咸鱼翻身", msg_count: 518, updated_at: at("20:40:12"), facts: [
      fact("base", "同一个问题喜欢问两遍。"),
      fact("fact", "刚入坑不久", 1, 172),
      fact("trend", "在研究星绘的技能", 1, 14)
    ] },
    { nickname: "路过的鸽子", msg_count: 203, updated_at: at("13:08:55"), facts: [
      fact("base", "常常说完一句就不见了。"),
      fact("joke", "约好的局经常说「下次一定」", 2, 64)
    ] },
    { nickname: "拉面不要葱", msg_count: 187, updated_at: at("09:05:31"), facts: [
      fact("fact", "周末才上线", 1, 180)
    ] },
    { nickname: "今天也没上分", msg_count: 156, updated_at: at("13:08:55"), facts: [
      fact("trend", "连着输了好几把", 1, 14),
      fact("joke", "名字就是每天的战报", 1, 41)
    ] },
    { nickname: "奶茶三分糖", msg_count: 92, updated_at: at("22:10:04", 2), facts: [
      fact("preference", "爱发表情，很少打字", 1, 157)
    ] },
    { nickname: "摸鱼学长", msg_count: 71, updated_at: at("15:36:20", 3), facts: [
      fact("base", "上班时间话最多。")
    ] },
    { nickname: "北边来的风", msg_count: 34, updated_at: at("21:50:48", 5), facts: [] },
    { nickname: "鸽子他哥", msg_count: 12, updated_at: at("18:02:11", 6), facts: [] }
  ];
  function notesOf(m) {
    return m.facts.filter(function (f) { return !f.hidden; }).map(function (f) { return LABEL[f.kind] + f.note.replace(/。$/, ""); }).join("；");
  }

  var BACKLOG = [{ id: "pending1", at: at("20:48:22"), nickname: "阿橘", text: "今晚几点上线？" }];
  var HELD = [{ id: "held1", hidden: true, reason: "输入拦截", at: at("20:41:10"), nickname: "阿橘", text: "上一条是游戏里截的图。" }];
  var TOGETHER = [{ id: "event1", at: at("20:43:18"), text: "晚上一起组队打排位", evidence: [
    { nickname: "阿橘", at: at("20:42:38"), text: "今晚还有人组队打排位吗？" },
    { nickname: "白给大师", at: at("20:43:18"), text: "算我一个" }
  ] }];

  var DIGESTS = [
    { id: 312, created_at: at("20:45:10"), msg_count: 60, digest_text: "晚上在约排位，阿橘一直缺个支援位。白给大师晒了一张结算截图，支援位拿了全场最佳。咸鱼翻身问守护星芒怎么算，已经答过是临时护甲。" },
    { id: 311, created_at: at("19:30:02"), msg_count: 58, digest_text: "夜猫子七号他们开了语音，让小绘先安静半小时。不吃香菜问这周末有没有新活动，查过，没找到新的公告。" },
    { id: 310, created_at: at("13:10:44"), msg_count: 60, digest_text: "午休时间在聊外卖，不吃香菜又因为香菜被调侃了一轮。今天也没上分说自己连着输了四把，大家在安慰他。" },
    { id: 309, created_at: at("09:05:31"), msg_count: 41, digest_text: "早上互相问了好。拉面不要葱说周末才有空上线，约了周六晚上一起打。" },
    { id: 308, created_at: at("23:20:15", 1), msg_count: 60, digest_text: "白给大师说了「这把稳了」，然后输了，群里刷了一排「稳了」。夜猫子七号想听新赛季的剧情，当时没人接话。" },
    { id: 307, created_at: at("21:02:33", 1), msg_count: 60, digest_text: "晚饭后凑了一车人打排位。咸鱼翻身刚入坑，问了一圈新手该练谁，大家推荐先从支援位上手。" }
  ];

  var GLOSSARY = [
    { term: "这把稳了", meaning: "多半要输", hits: 3, expires_at: later(268) },
    { term: "下把一定", meaning: "今晚不睡了", hits: 3, expires_at: later(255) },
    { term: "白给", meaning: "开局就倒。也拿来叫白给大师", hits: 3, expires_at: later(262) },
    { term: "支援到了", meaning: "人到了，技能还没好", hits: 2, expires_at: later(171) },
    { term: "下次一定", meaning: "约好的局要鸽", hits: 2, expires_at: later(166) },
    { term: "上分车", meaning: "周末固定的五人队", hits: 2, expires_at: later(148) },
    { term: "开会", meaning: "开语音打排位，不是真的开会", hits: 1, expires_at: later(12) },
    { term: "香菜警告", meaning: "有人点了带香菜的外卖", hits: 1, expires_at: later(9) },
    { term: "稳了", meaning: "「这把稳了」的简称，刷屏用", hits: 1, expires_at: later(6) }
  ];

  /* ───────── 4. 卡丘设定库：post("lore", …)（条目名、分类、段数、小节名取自随包的 data/strinova_lore.sqlite3） ───────── */

  var NOTES = "星绘诊疗笔记(主观记忆)";
  var CATS = [
    ["超弦体", 288, 24], ["角色剧情", 223, 62], ["主武器", 219, 25], ["剧情故事", 185, 15], ["誓约", 179, 9], ["活动剧情", 164, 21],
    ["赛季剧情", 148, 3], ["特别行动", 130, 17], ["战斗模式", 129, 20], ["玩法介绍", 121, 10], ["其它", 84, 5], ["档案馆", 78, 16],
    ["卡丘通讯", 63, 13], ["世界观设定", 54, 2], ["内容页面", 41, 5], ["地图", 40, 29], [NOTES, 31, 31], ["战术道具", 30, 10],
    ["游戏延伸", 26, 2], ["晶源体", 19, 5], ["移动端内容", 18, 2], ["副武器", 15, 4], ["近战武器", 12, 3], ["角色", 10, 3]
  ];
  // 每一类里带了哪些条目：[条目名, 段数]。超弦体带全了，别的类只带了段数最多的几个
  var ENTRIES = {
    "超弦体": [["汐", 23], ["玛德蕾娜·利里", 14], ["千代", 13], ["奥黛丽·格罗夫", 13], ["玛拉", 13], ["蕾欧娜", 13], ["香奈美", 13], ["伊薇特", 12],
               ["心夏", 12], ["拉薇", 12], ["明", 12], ["米雪儿·李", 12], ["艾卡", 12], ["芙拉薇娅", 12], ["信", 11], ["加拉蒂亚·利里", 11],
               ["忧雾", 11], ["梅瑞狄斯", 11], ["令", 10], ["星绘", 10], ["珐格兰丝", 10], ["白墨", 10], ["绯莎", 9], ["诺诺", 9]],
    "角色剧情": [["剧情故事/心夏羁绊剧情《过去的门扉，连接着未来》", 7], ["剧情故事/伊薇特羁绊剧情《完美的一天》", 6], ["剧情故事/伊薇特羁绊剧情《当情绪被看见》", 6],
                 ["剧情故事/星绘羁绊剧情《星尘的间奏》", 5], ["剧情故事/星绘羁绊剧情《第一颗星》", 5], ["剧情故事/星绘羁绊剧情《紫色的夕阳》", 5]],
    "主武器": [["雨晦", 12], ["绽放", 11], ["警探", 11], ["北极星", 10], ["卫冕", 10], ["校准仪", 10]],
    "剧情故事": [["剧情故事/梅瑞狄斯的故事——《寻求真理的旅途》", 19], ["剧情故事/明的故事——《热心市民》", 16], ["剧情故事/加拉蒂亚的故事——《知我所见》", 15],
                 ["剧情故事/千代个人故事——《挽弓之日》", 15], ["剧情故事/地图工坊——《来搭方块吧！轰隆隆的大工程》", 15], ["剧情故事/米雪儿个人故事——《超级玩家》", 15]],
    "誓约": [["伊薇特/誓约", 21], ["拉薇/誓约", 21], ["米雪儿·李/誓约", 21], ["奥黛丽·格罗夫/誓约", 20], ["心夏/誓约", 20], ["星绘/誓约", 20]],
    "活动剧情": [["剧情故事/玩玩闹闹沐春大聚餐", 18], ["剧情故事/同沐春风共此时", 13], ["剧情故事/与汐相纪", 12], ["剧情故事/浪潮翻涌之间", 12],
                 ["剧情故事/惊魂奇妙夜", 10], ["剧情故事/冬夜庄园与神秘客", 9], ["剧情故事/苹安平安同话童话", 6]],
    "赛季剧情": [["剧情故事/第4赛季赛季剧情", 60], ["剧情故事/第3赛季赛季剧情", 47], ["剧情故事/第2赛季赛季剧情", 41]],
    "特别行动": [["特别行动/26SP1赛季", 8], ["特别行动/26SP2赛季", 8], ["特别行动/26SP3赛季", 8], ["特别行动/26SP4赛季", 8], ["特别行动/第10赛季", 8], ["特别行动/第2赛季", 8]],
    "战斗模式": [["战斗模式/晶源感染", 21], ["战斗模式/地图工坊", 13], ["战斗模式/超弦推进", 11], ["战斗模式/一般爆破", 8], ["战斗模式/娱乐大厅", 8], ["战斗模式/弦区争夺", 7]],
    "玩法介绍": [["赫尔墨斯", 33], ["战斗模式", 28], ["誓约", 18], ["特别行动", 9], ["信用分", 6], ["好友", 6]],
    "其它": [["印迹", 27], ["喵言喵语", 26], ["成就", 15], ["游戏Tips", 14], ["梗百科", 2]],
    "档案馆": [["奥黛丽·格罗夫/档案馆", 17], ["白墨/档案馆", 10], ["米雪儿·李/档案馆", 10], ["心夏/档案馆", 6], ["星绘/档案馆", 6], ["玛德蕾娜·利里/档案馆", 6]],
    "卡丘通讯": [["伊薇特/卡丘通讯", 7], ["拉薇/卡丘通讯", 7], ["米雪儿·李/卡丘通讯", 7], ["奥黛丽·格罗夫/卡丘通讯", 6], ["心夏/卡丘通讯", 6], ["星绘/卡丘通讯", 6]],
    "世界观设定": [["卡拉彼丘世界观总结2.0", 42], ["角色阵营", 12]],
    "内容页面": [["活动", 13], ["地图", 9], ["玩家等级", 7], ["超弦体定位", 7], ["兑换码", 5]],
    "地图": [["404基地", 2], ["88区", 2], ["奥卡努斯", 2], ["极地研究所", 2], ["柯西街区", 2], ["欧拉港口", 2]],
    "战术道具": [["闪光弹", 4], ["减速雷", 3], ["拦截者", 3], ["治疗雷", 3], ["烟雾弹", 3], ["破片手雷", 3]],
    "游戏延伸": [["BGM", 19], ["联动", 7]],
    "晶源体": [["莉莉丝", 6], ["爆裂魔怪", 4], ["冥荆皇女", 3], ["刺镰魔怪", 3], ["血荆皇女", 3]],
    "移动端内容": [["战斗模式移动端", 9], ["超弦体天赋", 9]],
    "副武器": [["雪鸮", 6], ["小蜜蜂", 5], ["焚焰者", 2], ["重焰", 2]],
    "近战武器": [["大剑", 4], ["忍锋", 4], ["战镰", 4]],
    "角色": [["宣传车", 8], ["卡璐酱", 1], ["官博娘", 1]]
  };
  ENTRIES[NOTES] = ["星庇所", "崩溃症", "轮回治疗法", "意识修补法", "星芒咖啡 ver.23.8.19.62", "星绘·我是谁", "引航者·前辈", "心夏·欧泊的旧友",
    "奥黛丽·格罗夫", "白墨·乌尔比诺盟主", "香奈美·灵魂歌姬", "芙拉薇娅·复眼之蝶", "米雪儿·李·萌新搜查官", "信·黎明之手", "欧泊（PUS）", "剪刀手（Scissors）",
    "乌尔比诺（Urbino）", "巴布洛晶体", "卡丘身与逆弦化", "真实荒野", "科摩斯塔", "引航者与锚定巡查", "星绘的过去·朝露公馆", "记忆冗余与那个少女",
    "星空板与患者档案", "天文观测与冰淇淋", "纽特朗88区", "弦能回路与超弦体", "意识海", "星绘的底线", "关于其他角色"].map(function (t) { return [t, 1]; });

  // 带了片段清单的条目：[分类, [[片段编号, 小节, 优先级, 字数], …]]
  function run(from, section, p, sizes) { return sizes.map(function (n, i) { return [from + i, section, p, n]; }); }
  var CHUNKS = {
    "星绘": ["超弦体", [[1459, "角色", 1, 534], [1460, "角色技能", 1, 219], [1461, "角色技能", 1, 439], [1462, "角色技能", 1, 735], [1463, "角色技能", 1, 749],
                         [1464, "弦能增幅网络", 1, 726], [1465, "印迹", 1, 739], [1466, "印迹", 1, 149], [1467, "表情 > 游戏表情", 1, 571], [1468, "角色相关 > 相关剧情", 1, 83]]],
    "星绘/誓约": ["誓约", [[1481, "誓约等级奖励", 2, 247], [1482, "生日专属礼物", 2, 58]]
      .concat(run(1483, "赠送礼物好感度加成", 2, [606, 559, 626, 624, 575]), run(1488, "卡丘通讯", 2, [786, 566, 512, 446, 595, 552]),
              [[1494, "角色剧情", 2, 213], [1495, "角色小传 > 新的宇宙", 2, 438], [1496, "角色小传 > 裂缝", 2, 333], [1497, "角色小传 > 黯淡", 2, 365],
               [1498, "角色小传 > 前行", 2, 401], [1499, "角色小传 > 第一颗星", 2, 568], [1500, "回归信", 2, 420]])],
    "星绘/档案馆": ["档案馆", [[1475, "角色台词", 2, 50]].concat(run(1476, "卡丘通讯", 2, [754, 790, 620, 653, 491]))],
    "星绘/卡丘通讯": ["卡丘通讯", run(1469, "概览", 2, [788, 568, 514, 448, 597, 554])],
    "剧情故事/星绘羁绊剧情《第一颗星》": ["角色剧情", run(416, "概览", 2, [152, 679, 674, 655, 707])],
    "剧情故事/星绘羁绊剧情《星尘的间奏》": ["角色剧情", run(407, "概览", 2, [147, 827, 823, 818, 158])],
    "剧情故事/星绘羁绊剧情《紫色的夕阳》": ["角色剧情", run(421, "概览", 2, [166, 678, 692, 668, 739])],
    "剧情故事/玩玩闹闹沐春大聚餐": ["活动剧情", run(530, "欧泊", 2, [771, 773, 774, 771, 775, 782, 125])
      .concat(run(537, "乌尔比诺", 2, [817, 817, 830, 813, 817, 161]), run(543, "剪刀手", 2, [672, 777, 659, 650, 651]))],
    "剧情故事/同沐春风共此时": ["活动剧情", run(243, "概览", 2, [91, 509, 510, 688, 724, 616, 659, 562, 574, 484, 494, 781, 780])],
    "剧情故事/苹安平安同话童话": ["活动剧情", [[817, "序章", 2, 578], [818, "第一章", 2, 402], [819, "第二章", 2, 459], [820, "第三章", 2, 249], [821, "第四章", 2, 321], [822, "第五章", 2, 691]]],
    "星绘·我是谁": [NOTES, [[6, "核心认知", 0, 248]]],
    "星庇所": [NOTES, [[1, "核心认知", 0, 288]]],
    "北极星": ["主武器", [[880, "武器", 2, 511], [881, "弦能增幅网络", 2, 487], [882, "武器详细数据", 2, 664], [883, "武器外观", 2, 144], [884, "超弦体移速表", 2, 655],
                          [885, "武器原型", 2, 107], [886, "武器原型 > 基本规格", 2, 388], [887, "武器原型 > 概述", 2, 775], [888, "武器原型 > 概述", 2, 673], [889, "武器原型 > 概述", 2, 194]]]
  };
  // 「星绘」这十段各讲了什么。是我写的说明，不是原文
  var PREVIEW = {
    1459: "基本资料：乌尔比诺的支援位，星庇所的建立者，18 岁，生日 9 月 26 日。爱好是天文观测和调星芒咖啡，喜欢冰激凌。能用的武器是北极星和静风。",
    1460: "四个技能的概述：主动「守护星芒」、被动「星弦甲生」、终极「星空之门」、战术「塑甲星芒」，都和护甲有关。",
    1461: "守护星芒的数值：初始 2 个，冷却 25 秒，前摇约 0.25 秒，半径 30 米。命中后队友和自己各加 35 点临时护甲，持续 10 秒。",
    1462: "守护星芒（续）：三个觉醒各自多给什么，以及不同模式下数值的差别。",
    1463: "星空之门的数值：双方各加 100 点临时护甲，传送要读条 3 秒，读条时可以取消。",
    1464: "爆破模式的增幅项：守护星芒冷却减 8 秒（25 秒变 17 秒）、上限加到 3 个，星弦甲生恢复速度翻倍，等等。",
    1465: "一到三级印迹的名字和获得方式。",
    1466: "四级印迹的获得方式。",
    1467: "游戏表情的名字、台词和获得方式。",
    1468: "点到的相关剧情：乌尔比诺、玩玩闹闹沐春大聚餐、同沐春风共此时、苹安平安同话童话。"
  };
  // 和「星绘」连着的条目，以及是凭什么连上的。后端是照条目名和别名推的：同名打头的页面、名字打头的剧情、共用一个叫法的条目
  var KIN_OF_HER = [
    ["星绘/誓约", "同名页面"], ["星绘/档案馆", "同名页面"], ["星绘/卡丘通讯", "同名页面"],
    ["剧情故事/星绘羁绊剧情《第一颗星》", "羁绊剧情"], ["剧情故事/星绘羁绊剧情《星尘的间奏》", "羁绊剧情"], ["剧情故事/星绘羁绊剧情《紫色的夕阳》", "羁绊剧情"],
    ["北极星", "同一个叫法"], ["星绘·我是谁", "同一个叫法"]
  ];
  // 别名表的一部分：[别名, 指向的条目, 是不是强别名]
  // 条目和片段的数是真库里的；别名只带了下面这一部分，所以别名的数照这张表算，免得和别名表对不上
  function loreStats() {
    return { titles: 336, chunks: 2307, aliases: ALIASES.length, strong: ALIASES.filter(function (x) { return x[2]; }).length, notes: 31 };
  }
  var ALIASES = [
    ["星绘", "星绘", 1], ["星理恵", "星绘", 1], ["Celestia", "星绘", 1], ["守护星芒", "星绘", 1], ["星空之门", "星绘", 1], ["塑甲星芒", "星绘", 1],
    ["星弦甲生", "星绘", 1], ["北极星", "星绘", 1], ["北极星", "北极星", 1], ["星绘", "星绘·我是谁", 1], ["星庇所", "星庇所", 1], ["88区", "星庇所", 1],
    ["意识修补", "星庇所", 1], ["星空板", "星空板与患者档案", 1], ["朝露公馆", "星绘的过去·朝露公馆", 1], ["星芒咖啡", "星芒咖啡 ver.23.8.19.62", 1],
    ["锚定巡查", "引航者与锚定巡查", 1], ["引航者", "引航者与锚定巡查", 0], ["引航者", "引航者·前辈", 0], ["意识海", "意识海", 1],
    ["崩溃症", "崩溃症", 1], ["逆弦化", "崩溃症", 1], ["卡丘身", "卡丘身与逆弦化", 1], ["弦化", "弦能回路与超弦体", 1], ["超弦体", "弦能回路与超弦体", 1],
    ["卡丘", "卡拉彼丘世界观总结2.0", 1], ["卡拉彼丘", "卡拉彼丘世界观总结2.0", 1], ["乌尔比诺", "乌尔比诺（Urbino）", 1], ["纽特朗", "乌尔比诺（Urbino）", 1],
    ["欧泊", "欧泊（PUS）", 1], ["PUS", "欧泊（PUS）", 1], ["剪刀手", "剪刀手（Scissors）", 0], ["心夏", "心夏", 1], ["大狙", "心夏", 0], ["大狙", "香奈美", 0],
    ["米雪儿", "米雪儿·李", 1], ["猫猫", "米雪儿·李", 0], ["火力大喵", "米雪儿·李", 1], ["奥黛丽", "奥黛丽·格罗夫", 1], ["加拉蒂亚", "加拉蒂亚·利里", 1],
    ["玛德蕾娜", "玛德蕾娜·利里", 1], ["破晓帷幕", "令", 1], ["信", "信", 0], ["汐", "汐", 0]
  ];

  var ALL = [];                                       // 带进来的全部条目。条目名会重（「奥黛丽·格罗夫」在超弦体和星绘笔记里各有一条），要连分类一起认
  CATS.forEach(function (c) {
    (ENTRIES[c[0]] || []).forEach(function (e) { ALL.push({ title: e[0], category: c[0], chunks: e[1] }); });
  });
  function entryOf(title, category) {
    var same = ALL.filter(function (x) { return x.title === title; });
    return same.filter(function (x) { return x.category === category; })[0] || same[0] || null;
  }
  function relatedOf(title) {
    var out = [], seen = {};
    function push(t, kin) {
      var e = entryOf(t);
      if (t !== title && e && !seen[t]) { seen[t] = 1; out.push({ title: t, category: e.category, chunks: e.chunks, kin: kin }); }
    }
    if (title === "星绘") { KIN_OF_HER.forEach(function (k) { push(k[0], k[1]); }); return out; }
    var mine = KIN_OF_HER.filter(function (k) { return k[0] === title; })[0];
    if (mine) {                                       // 从星绘连出去的条目：连回星绘，再连同一支的
      push("星绘", "主条目");
      KIN_OF_HER.forEach(function (k) { if (k[1] === mine[1]) push(k[0], k[1]); });
      return out;
    }
    var main = title.indexOf("/") > 0 && title.indexOf("剧情故事/") !== 0 ? title.split("/")[0] : "";
    if (main) push(main, "主条目");
    var stem = main || title;                         // 同一个名字打头的页面，和名字出现在标题里的剧情
    ALL.forEach(function (x) {
      if (x.title.indexOf(stem + "/") === 0) push(x.title, "同名页面");
      else if (x.title.indexOf("剧情故事/" + stem) === 0) push(x.title, "相关剧情");
    });
    return out;
  }

  /* ───────── 对外：一个函数 ───────── */

  function clone(x) { return JSON.parse(JSON.stringify(x)); }
  function has(text, q) { return String(text).toLowerCase().indexOf(q) >= 0; }
  function fail(text) { return { ok: false, error: text }; }
  function done(x) { x = x || {}; x.ok = true; return x; }
  function paged(rows, body, size) {
    var n = Math.max(1, Math.min(100, body.size || size)), p = Math.max(1, body.page || 1);
    return rows.slice((p - 1) * n, p * n);
  }
  function tag(text) {                                // 示例里的不透明编号。真的是后端用一次性的密钥算的
    var h = 2166136261, i;
    for (i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619); }
    return ("0000000" + (h >>> 0).toString(16)).slice(-8);
  }
  function memberId(m) { return tag(ROOM + m.nickname) + tag(m.nickname + ROOM); }
  function factId(f) { return tag(f.note) + tag("note" + f.note); }

  // 记录列表：按状态和搜索筛，新的在前。总数按实际可翻阅的条目计算
  function matching(body, keep) {
    var status = body.status || "all", q = String(body.q || "").trim().toLowerCase();
    var rows = RECORDS.filter(function (x) {
      if (!keep(x)) return false;
      if (body.model != null && (x.model || "") !== body.model) return false;
      if (body.mode != null && (x.mode || "") !== body.mode) return false;
      if (status === "reviewed" ? statusOf(x) === "pending" : status !== "all" && statusOf(x) !== status) return false;
      return !q || [x.nickname, x.text, x.caption, x.reply, x.note, x.preferred].some(function (t) { return has(t, q); });
    }).sort(function (x, y) { return y.at - x.at || y.id - x.id; });
    return { rows: rows, status: status, q: q };
  }

  /* 没保存的复盘。后端按后台账号记在插件的数据目录里；示例里没有后端，记在这台浏览器上，
     所以单独打开静态稿、在官网的试用页上，刷新整页以后草稿也还在。存不了的时候就只留在这一页里 */
  var DRAFT_KEY = "starboard.demo.drafts", KEPT = {};
  try { KEPT = JSON.parse(localStorage.getItem(DRAFT_KEY)) || {}; } catch (e) { KEPT = {}; }
  function keepDrafts() { try { localStorage.setItem(DRAFT_KEY, JSON.stringify(KEPT)); } catch (e) { /* 存不了就只管这一页 */ } }
  function draftOf(d) {                               // 和后端收的一样：两个分数、两段字、批没批准、当时的版本号
    function score(v) { return typeof v === "number" && v >= 0 && v <= 5 && v === Math.floor(v); }
    if (!d || typeof d !== "object" || !score(d.ds) || !score(d.rs) || typeof d.preferred !== "string" || typeof d.note !== "string") return null;
    if (d.preferred.length > 2400 || d.note.length > 800) return null;
    return { ds: d.ds, rs: d.rs, preferred: d.preferred.trim(), note: d.note.trim(), approved: d.approved === true, revision: d.revision || 0, at: Date.now() / 1000 };
  }

  function panel(body) {
    var a = body.action, m, seen = {}, out = {};
    if (a === "boot") return done(bootOf());
    if (a === "summarize" && body.group === ROOM) {
      if (BACKLOG.length) DIGESTS.unshift({ id: "demo" + Date.now(), created_at: Date.now() / 1000, msg_count: BACKLOG.length, digest_text: "聊起了今晚的排位，几位群友在商量组队。" });
      BACKLOG.length = 0;
      return done({ started: true });
    }
    if (a === "look") return ["paper", "lobby", "tablet"].indexOf(body.look) < 0 ? fail("没有这套外观") : done({ look: body.look });
    if (a === "shade") return ["", "light", "dark"].indexOf(body.shade) < 0 ? fail("只有开灯和关灯两种") : done({ shade: body.shade });
    if (body.group !== ROOM) return fail("群聊不可用");
    if (a === "names") {                              // 这间分所出现过的昵称：记录里的在前（新的在前），再是群记忆里认识的
      RECORDS.slice().sort(function (x, y) { return y.at - x.at; }).concat(MEMBERS).forEach(function (x) { seen[x.nickname] = 1; });
      return done({ names: Object.keys(seen) });
    }
    if (a === "drafts") {                             // 记录没了的草稿不给，顺手丢掉
      Object.keys(KEPT).forEach(function (id) { if (find(Number(id))) out[id] = KEPT[id]; else delete KEPT[id]; });
      return done({ items: out });
    }
    if (a === "draft") {
      if (body.draft == null) { delete KEPT[body.id]; keepDrafts(); return done({ kept: false }); }
      m = draftOf(body.draft);
      if (!m) return fail("草稿无效");
      if (!find(body.id)) return fail("记录不存在或已过期");
      KEPT[body.id] = m;
      keepDrafts();
      return done({ kept: true });
    }
    if (a === "counts") {
      return done({ counts: clone(TOTAL), models: Array.from(new Set(RECORDS.map(function (x) { return x.model; }).filter(Boolean))).sort(), spoke: TOTAL.chime + TOTAL.direct + TOTAL.followup,
                    reviewed: STATUS_TOTAL.reviewed, approved: STATUS_TOTAL.approved, pending: STATUS_TOTAL.pending });
    }
    if (a === "records") {                            // 「没开口」的两半：想接没接、旁听
      if (body.kind !== "near" && body.kind !== "idle") return fail("筛选项无效");
      m = matching(body, function (x) { return x.kind === "silent" && isNear(x) === (body.kind === "near"); });
      return done({ total: m.rows.length, items: paged(m.rows, body, 20).map(brief) });
    }
    if (a === "summary") return done({ items: summaryOf(true) });
    return fail("操作无效");
  }

  function detailOf(r) {
    var item = brief(r);
    ["quote", "draft", "vision_model", "search", "prompt_version", "evidence", "decision"].forEach(function (k) { item[k] = r[k]; });
    if (r.trace) item.trace = r.trace;
    var before = r.previous_id && find(r.previous_id);
    if (before) item.previous = { nickname: before.nickname, text: before.text, reply: before.reply };
    item.context = contextOf(r);
    return item;
  }
  function exported() {                               // 和后端导出的格式一样：昵称换成「群友」，一行一条
    return RECORDS.filter(function (x) { return x.approved && x.preferred; }).sort(function (x, y) { return x.id - y.id; }).map(function (x) {
      var skip = x.preferred.toUpperCase() === "SKIP";
      function mask(t) { return t.split(x.nickname).join("群友").replace(/@[^\s，。！？、：:]{1,40}/g, "@群友"); }
      var said = [["引用：", x.quote], ["群友：", x.text], ["图注：", x.caption]].filter(function (p) { return p[1]; }).map(function (p) { return mask(p[0] + p[1]); });
      var line = { task: skip ? "decision" : "dialogue", kind: x.kind, prompt_version: x.prompt_version, decision_score: x.decision_score,
                   reply_score: x.reply_score, messages: [{ role: "user", content: said.join("\n") }] };
      if (skip) line.action = "pass"; else line.messages.push({ role: "assistant", content: mask(x.preferred) });
      return JSON.stringify(line) + "\n";
    });
  }

  function review(body) {
    var a = body.action, r, m, lines;
    if (a === "groups") {
      return done({ groups: [{ id: ROOM, label: "八十八区开黑群 · " + ROOM.slice(0, 5), count: TOTAL.all, pending: STATUS_TOTAL.pending }], retention_days: 14 });
    }
    if (body.group !== ROOM) return fail("群聊不可用");
    if (a === "list") {
      var kind = body.kind || "all";
      if (["all", "chime", "direct", "followup", "silent"].indexOf(kind) < 0) return fail("筛选项无效");
      m = matching(body, function (x) { return kind === "all" || x.kind === kind; });
      return done({ total: m.rows.length,
                    items: paged(m.rows, body, 20).map(brief) });
    }
    if (a === "summary") return done({ items: summaryOf(false) });
    if (a === "export") { lines = exported(); return done({ jsonl: lines.join(""), count: lines.length }); }
    r = find(body.id);
    if (!r) return fail("记录不存在或已过期");
    if (a === "detail") return done({ item: detailOf(r) });
    if (a !== "save" && a !== "delete") return fail("操作无效");
    if (body.revision !== r.revision) return fail("记录已有变化，请刷新后重新审阅");
    if (a === "delete") {
      tally(r, -1);
      STATUS_TOTAL.all -= 1;
      TOTAL.all -= 1;
      TOTAL[r.kind] -= 1;
      if (r.kind === "silent") TOTAL[isNear(r) ? "near" : "idle"] -= 1;
      RECORDS.splice(RECORDS.indexOf(r), 1);
      return done();
    }
    if (body.approved && !String(body.preferred || "").trim()) return fail("导出前请填入期望回复，期望旁听可写 SKIP");
    tally(r, -1);
    r.decision_score = body.decision_score || 0;
    r.reply_score = body.reply_score || 0;
    r.preferred = String(body.preferred || "");
    r.note = String(body.note || "");
    r.approved = !!body.approved;
    tally(r, 1);
    r.revision += 1;
    return done({ item: detailOf(r) });
  }

  // 群记忆和记录走同一道门：认的是记录库里的分所编号，没开记录的分所这里什么都不给
  function memory(body) {
    var a = body.action, m, rows;
    if (body.group !== ROOM) return fail("群聊不可用");
    if (a === "members") {
      var q = String(body.q || "").trim().toLowerCase();
      var ranked = MEMBERS.slice().sort(function (x, y) { return y.msg_count - x.msg_count; });
      rows = MEMBERS.filter(function (x) { return !q || has(x.nickname, q) || has(notesOf(x), q); })
        .sort(function (x, y) { return body.sort === "most" ? y.msg_count - x.msg_count : y.updated_at - x.updated_at; });
      return done({ total: rows.length, known: MEMBERS.length, noted: MEMBERS.filter(function (x) { return x.facts.length; }).length,
        items: paged(rows, body, 12).map(function (x) {
          return { id: memberId(x), nickname: x.nickname, notes: notesOf(x), msg_count: x.msg_count, updated_at: x.updated_at, rank: ranked.indexOf(x) + 1,
                   facts: x.facts.map(function (f) { return { id: factId(f), note: f.note, source: "manual", hidden: !!f.hidden, kind: f.kind, hits: f.hits, expires_at: f.expires_at }; }) };
        }) });
    }
    var lists = { digests: DIGESTS, held: HELD, experiences: TOGETHER, backlog: BACKLOG };
    if (a === "digests" || a === "held" || a === "experiences" || a === "backlog") {
      rows = lists[a];
      return done({ total: rows.length, items: paged(rows, body, 5) });
    }
    if (a === "change" && lists[body.section]) {
      rows = lists[body.section];
      var atRow = rows.findIndex(function (row) { return row.id === body.id; });
      if (atRow < 0) return fail("记录已变动");
      if (body.section === "held" && body.op === "restore") BACKLOG.push(rows[atRow]);
      if (body.section === "backlog") HELD.push(Object.assign({}, rows[atRow], { hidden: true, reason: "手动隔离" }));
      if (body.section === "held" || body.section === "backlog" || body.op === "delete") rows.splice(atRow, 1);
      else rows[atRow].hidden = body.op === "hide";
      return done();
    }
    if (a === "glossary") {                           // used：印证过两次以上的，她回答时才会用
      return done({ total: GLOSSARY.length, items: paged(GLOSSARY, body, 50).map(function (g) {
        return { term: g.term, meaning: g.meaning, hits: g.hits, expires_at: g.expires_at, used: g.hits >= 2 };
      }) });
    }
    if (a === "forget" || a === "fact") {
      m = MEMBERS.filter(function (x) { return memberId(x) === body.member; })[0];
      if (!m) return fail("这位群友的记录有变化，请刷新后再试");
      rows = m.facts.filter(function (f) { return factId(f) !== body.fact; });
      if (rows.length === m.facts.length) return fail("这条印象已经不在了，请刷新");
      if (a === "fact") {
        var f = m.facts.find(function (item) { return factId(item) === body.fact; });
        if (body.op === "confirm") f.note = body.note;
        f.hidden = body.op === "hide";
      } else m.facts = rows;
      return done();
    }
    return fail("操作无效");
  }

  var FILLER = "（示例数据没有带这一段的原文。接在面板上，这里是设定库里的原文。）";
  function chunkOf(c, category, title) {
    var text = PREVIEW[c[0]] || FILLER;
    return { id: c[0], title: title, category: category, section: c[1], priority: c[2], chars: text.length, text: text };
  }
  function blanks(e) {                                // 没带片段清单的条目：按段数摆上空段
    var out = [], i;
    for (i = 0; i < e.chunks; i++) out.push([9000 + i, "概览", e.category === NOTES ? 0 : 2, 0]);
    return out;
  }
  function lore(body) {
    var a = body.action, q = String(body.q || "").trim().toLowerCase(), rows, e;
    if (a === "overview") {
      return done({ stats: loreStats(),
                    categories: CATS.map(function (c) { return { name: c[0], chunks: c[1], titles: c[2] }; }) });
    }
    if (a === "entries") {                            // 示例里每一类只带了几个条目，total 报的是带进来的个数
      var cat = body.category || "";
      rows = ALL.filter(function (x) {
        return (!cat || x.category === cat) && (!q || has(x.title, q) || ALIASES.some(function (n) { return n[1] === x.title && has(n[0], q); }));
      }).sort(function (x, y) { return y.chunks - x.chunks; });
      return done({ total: rows.length, items: paged(rows, body, 30) });
    }
    if (a === "entry") {
      e = entryOf(body.title, body.category);
      if (!e) return fail("没有这个条目");
      var meta = CHUNKS[e.title] && CHUNKS[e.title][0] === e.category ? CHUNKS[e.title][1] : blanks(e);
      return done({ title: e.title, category: e.category, total: meta.length,
                    aliases: ALIASES.filter(function (x) { return x[1] === e.title && x[0] !== e.title; }).map(function (x) { return { alias: x[0], strong: !!x[2] }; }),
                    chunks: meta.map(function (c) { var k = chunkOf(c, e.category, e.title); return { id: k.id, section: k.section, priority: k.priority, chars: k.chars, text: k.text }; }),
                    related: relatedOf(e.title) });
    }
    if (a === "aliases") {
      rows = ALIASES.filter(function (x) { return !q || has(x[0], q) || has(x[1], q); });
      return done({ total: rows.length, items: paged(rows, body, 50).map(function (x) { return { alias: x[0], target: x[1], strong: !!x[2] }; }) });
    }
    if (a === "probe") {                              // 试一句话：认出哪些名字，回答前带上哪几段，她自己去翻又会翻到哪几段
      if (!q) return fail("先写一句话");
      var names = [], seen = {}, hits = [], more = [];
      function of(title, ids) {
        var meta = CHUNKS[title];
        return !meta ? [] : meta[1].filter(function (c) { return !ids || ids.indexOf(c[0]) >= 0; }).map(function (c) { return chunkOf(c, meta[0], title); });
      }
      ALIASES.forEach(function (x) {
        if (q.indexOf(x[0].toLowerCase()) >= 0 && !seen[x[1]]) { seen[x[1]] = 1; names.push({ alias: x[0], target: x[1], strong: !!x[2] }); }
      });
      if (q.indexOf("守护星芒") >= 0) { hits = of("星绘", [1461, 1462, 1460, 1459]); more = of("星绘", [1463, 1464]); }
      else names.forEach(function (n) { if (hits.length < 4) hits = hits.concat(of(n.target).slice(0, 1)); });
      return done({ names: names, ahead: true, hits: hits, limit: { top: 4, chars: 2000 }, search: more });
    }
    return fail("操作无效");
  }

  var SLOW = Number((/[?&]slow=(\d+)/.exec(location.search) || [])[1] || 0);
  var ROUTES = { panel: panel, review: review, memory: memory, lore: lore };
  window.StarboardDemo = {
    post: function (name, body) {
      if (!ROUTES[name]) return Promise.reject(new Error("示例数据里没有 " + name));
      var out = clone(ROUTES[name](body || {}));
      return new Promise(function (ok) { if (SLOW) setTimeout(function () { ok(out); }, SLOW); else ok(out); });
    }
  };
})();
