(function () {
  "use strict";

  const state = {
    viewer: null,
    meta: null,
    prefs: null,
    date: null,
    view: "all",
    includeFinished: true,
    scenes: [],
    toastTimer: null,
  };
  const $ = (id) => document.getElementById(id);
  const esc = (value) =>
    String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));

  function viewerId() {
    const fromUrl = new URL(location.href).searchParams.get("viewer");
    if (fromUrl) return fromUrl;
    let id = localStorage.getItem("nba-assistant-viewer");
    if (!id) {
      id = "b-" + (window.crypto && crypto.randomUUID
        ? crypto.randomUUID().slice(0, 8)
        : Math.random().toString(36).slice(2, 10));
      localStorage.setItem("nba-assistant-viewer", id);
    }
    return id;
  }

  async function api(path, options) {
    const response = await fetch(path, options);
    let body = {};
    try {
      body = await response.json();
    } catch (error) {
      body = { error: "响应不是合法 JSON" };
    }
    if (!response.ok) {
      const failure = new Error(body.error || ("请求失败：" + response.status));
      failure.body = body;
      throw failure;
    }
    return body;
  }

  function toast(message, ok) {
    const node = $("toast");
    node.textContent = message;
    node.className = "toast" + (ok ? " ok" : "");
    node.hidden = false;
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => { node.hidden = true; }, ok ? 2600 : 6000);
  }

  function showError(message) {
    const node = $("pref-error");
    node.textContent = message;
    node.hidden = false;
  }

  function clearError() {
    const node = $("pref-error");
    node.textContent = "";
    node.hidden = true;
  }

  function optionList(select, items, emptyLabel) {
    const options = [];
    if (emptyLabel !== null) options.push('<option value="">' + esc(emptyLabel) + "</option>");
    items.forEach((item) => {
      options.push('<option value="' + esc(item.value) + '">' + esc(item.label) + "</option>");
    });
    select.innerHTML = options.join("");
  }

  function windowLabel(key) {
    const meta = state.meta;
    if (!meta) return key;
    const found = meta.timeWindows.find((item) => item.key === key);
    return found ? found.label : key;
  }

  function viewOption(key) {
    const meta = state.meta;
    if (!meta || !meta.viewWindows) return { key: key, label: key, detail: "" };
    return meta.viewWindows.find((item) => item.key === key)
      || { key: key, label: key, detail: "" };
  }

  function renderWindowButtons() {
    const meta = state.meta;
    if (!meta || !meta.viewWindows) return;
    $("window-seg").innerHTML = meta.viewWindows.map((option) => {
      const pressed = option.key === state.view ? "true" : "false";
      return [
        '<button type="button" class="seg-btn" data-window="' + esc(option.key) + '"',
        ' data-testid="window-' + esc(option.key) + '" aria-pressed="' + pressed + '">',
        '<span class="seg-label">' + esc(option.label) + "</span>",
        '<span class="seg-detail">' + esc(option.detail) + "</span>",
        "</button>",
      ].join("");
    }).join("");
  }

  function markWindowButtons() {
    document.querySelectorAll("#window-seg .seg-btn").forEach((button) => {
      button.setAttribute("aria-pressed", button.dataset.window === state.view ? "true" : "false");
    });
  }

  function fillStaticSelects(meta) {
    optionList($("pref-home"), meta.teams.map((team) => ({
      value: team.name, label: team.name + "（第" + team.rank + "，胜率 " + Math.round(team.winPct * 100) + "%）",
    })), "不限主队");
    optionList($("pref-star"), meta.stars.map((name) => ({ value: name, label: name })), "不限球星");
    optionList($("pref-competition"), meta.competitions.map((name) => ({ value: name, label: name })), null);
    optionList($("pref-window"), meta.timeWindows.map((item) => ({ value: item.key, label: item.label })), null);
    optionList($("date-select"), meta.summary.dates.map((date) => ({ value: date, label: date })), null);

    const counts = meta.summary.statusCounts;
    $("meta-line").textContent =
      "合成赛程 " + meta.summary.games + " 场 · 未开始 " + counts.scheduled +
      " / 进行中 " + counts.live + " / 已结束 " + counts.final +
      " · 时区 " + meta.summary.timezone;
    $("meta-chips").innerHTML = [
      "当前比赛日 " + meta.summary.currentDate,
      "合成数据 " + meta.summary.teams + " 支球队",
      "时区 " + meta.summary.timezone,
    ].map((text) => '<li class="chip">' + esc(text) + "</li>").join("");
    $("tz-note").textContent = meta.summary.timezone;
    renderWindowButtons();
  }

  function summaryText(prefs) {
    return "主队 " + (prefs.homeTeam || "不限") +
      " · 球星 " + (prefs.starPlayer || "不限") +
      " · 赛事 " + prefs.competition +
      " · 时段 " + windowLabel(prefs.timeWindow) +
      " · 条数 " + prefs.topN +
      (prefs.onlyHomeTeam ? " · 只看主队" : "");
  }

  function applyPrefs(prefs) {
    state.prefs = prefs;
    $("pref-home").value = prefs.homeTeam;
    $("pref-star").value = prefs.starPlayer;
    $("pref-competition").value = prefs.competition;
    $("pref-window").value = prefs.timeWindow;
    $("pref-topn").value = String(prefs.topN);
    $("pref-only-home").checked = Boolean(prefs.onlyHomeTeam);
    $("pref-saved").textContent = "当前保存：" + summaryText(prefs);
    $("pref-summary-line").textContent = summaryText(prefs);
  }

  function statusClass(status) {
    return "status status-" + status;
  }

  function formatDelta(value) {
    const text = Math.abs(value).toFixed(2).replace(/0$/, "");
    return (value < 0 ? "-" : "+") + text;
  }

  function breakdownHtml(item) {
    const detail = item.breakdown || { rows: [], total: item.score, formula: "" };
    const rows = detail.rows.map((row) => {
      const negative = row.delta < 0;
      const delta = formatDelta(row.delta);
      return [
        '<li class="bd-row' + (negative ? " bd-negative" : "") + '"',
        ' data-factor="' + esc(row.key) + '" data-kind="' + esc(row.kind) + '">',
        '<span class="bd-label">' + esc(row.label) + "</span>",
        '<span class="bd-delta" data-testid="bd-delta">' + delta + "</span>",
        '<span class="bd-text">' + esc(row.text) + "</span>",
        "</li>",
      ].join("");
    }).join("");
    return [
      '<div class="breakdown" id="bd-' + esc(item.id) + '" data-testid="breakdown-panel"',
      ' data-game-id="' + esc(item.id) + '" hidden>',
      '<ul class="bd-rows" data-testid="breakdown-rows">' + rows + "</ul>",
      '<div class="bd-total"><span>合计</span>',
      '<span class="bd-total-value" data-testid="breakdown-total">' + item.score.toFixed(1) + "</span></div>",
      '<p class="bd-formula">' + esc(detail.formula || "合计 = round(Σ分项 + 关注度×0.15 + 反馈扣分, 1)") + "</p>",
      "</div>",
    ].join("");
  }

  function cardHtml(item) {
    const live = item.live
      ? '<p class="live-line">' + esc(item.live.period + " 节 · 剩 " + item.live.clock +
          " · " + item.live.homeScore + "-" + item.live.awayScore +
          " · 势头 " + item.live.momentum) + "</p>"
      : "";
    const crossBadge = item.crossMidnight
      ? '<span class="cross">跨午夜 · 次日 ' + esc(item.endLabel) + " 结束</span>"
      : "";
    const badge = item.feedback && item.feedback !== "none"
      ? '<span class="badge' + (item.feedback === "watched" ? " watched" : "") + '" data-testid="feedback-badge">' +
        esc(item.feedbackNote) + "</span>"
      : "";
    const score = Number(item.score).toFixed(1);
    return [
      '<article class="card' + (item.feedback === "not_interested" ? " is-muted" : "") + '"',
      ' data-game-id="' + esc(item.id) + '" data-testid="reco-card" data-score="' + score + '">',
      '<div class="card-head">',
      '<span class="' + statusClass(item.status) + '" data-testid="card-status">' + esc(item.statusLabel) + "</span>",
      '<span class="tag">' + esc(item.competition) + "</span>",
      '<span class="tag broadcast">' + esc(item.broadcast) + "</span>",
      '<span class="score-wrap"><span class="score-label">综合分</span>',
      '<span class="score" data-testid="card-score">' + score + "</span></span>",
      "</div>",
      '<h3 class="matchup" data-testid="card-matchup">' + esc(item.away) +
        '<span class="vs">vs</span>' + esc(item.home) + "</h3>",
      '<div class="time-row" data-testid="card-time"><span>开赛 ' + esc(item.tipoffLabel) + "</span>" +
        "<span>预计结束 " + esc(item.endLabel) + "</span>" + crossBadge + "</div>",
      live,
      '<p class="reason"><span class="reason-label">推荐理由</span>' + esc(item.reasonText) + "</p>",
      badge,
      '<div class="card-actions">',
      '<button type="button" class="btn ghost bd-toggle" data-action="toggle-breakdown" data-game="' + esc(item.id) + '"',
      ' aria-expanded="false" aria-controls="bd-' + esc(item.id) + '" data-testid="breakdown-toggle">评分明细</button>',
      '<button type="button" class="btn ghost" data-action="not_interested" data-game="' + esc(item.id) + '">不感兴趣</button>',
      '<button type="button" class="btn ghost" data-action="watched" data-game="' + esc(item.id) + '">已观看</button>',
      '<button type="button" class="btn ghost" data-action="clear" data-game="' + esc(item.id) + '">取消标记</button>',
      "</div>",
      breakdownHtml(item),
      "</article>",
    ].join("");
  }

  function filterNote(meta) {
    const option = viewOption(state.view);
    const parts = [
      "当前筛选：" + meta.date,
      option.label + "（" + meta.windowLabel + "）",
      state.includeFinished ? "含已结束" : "不含已结束",
    ];
    if (!state.includeFinished && meta.finishedHidden) {
      parts.push("已隐藏已结束 " + meta.finishedHidden + " 场");
    }
    parts.push("匹配 " + meta.matching + " 场");
    return parts.join(" · ");
  }

  function renderRecommendations(payload) {
    const meta = payload.meta;
    markWindowButtons();
    $("date-select").value = meta.date;
    $("include-finished").setAttribute("aria-pressed", state.includeFinished ? "true" : "false");
    $("filter-note").textContent = filterNote(meta);

    const parts = [
      "比赛日 " + meta.date,
      "匹配 " + meta.matching + " 场",
      "显示 " + meta.shown + " 场",
      "TopN=" + meta.topN,
    ];
    if (meta.coldStart) parts.push("冷启动 · 热门排序");
    $("reco-meta").textContent = parts.join(" · ");

    const note = $("reco-note");
    if (meta.note) {
      note.textContent = meta.note;
      note.hidden = false;
    } else {
      note.hidden = true;
      note.textContent = "";
    }

    const list = $("reco-list");
    if (payload.items.length) {
      list.innerHTML = payload.items.map(cardHtml).join("");
    } else {
      const hint = esc(meta.date) + " · " + esc(meta.windowLabel) + " · " +
        (state.includeFinished ? "含已结束" : "不含已结束") +
        "：匹配 0 场。换个比赛日、放宽时段，或打开「含已结束」再试。";
      list.innerHTML = [
        '<div class="empty" data-testid="reco-empty">',
        '<p class="empty-title">当前筛选下没有匹配的比赛</p>',
        '<p class="empty-hint">' + hint + "</p>",
        "</div>",
      ].join("");
    }

    const strip = $("feedback-strip");
    if (payload.feedbackItems && payload.feedbackItems.length) {
      strip.hidden = false;
      $("feedback-items").innerHTML = payload.feedbackItems.map((item) =>
        "<li data-feedback-item=\"" + esc(item.id) + "\">" + esc(item.matchup) + " · " + esc(item.label) + "</li>").join("");
    } else {
      strip.hidden = true;
      $("feedback-items").innerHTML = "";
    }
  }

  let requestSeq = 0;

  async function loadRecommendations(date) {
    const target = date || state.date || (state.meta && state.meta.summary.currentDate);
    const query = "?viewer=" + encodeURIComponent(state.viewer) +
      "&date=" + encodeURIComponent(target) +
      "&window=" + encodeURIComponent(state.view) +
      "&includeFinished=" + (state.includeFinished ? "1" : "0");
    const seq = ++requestSeq;
    const payload = await api("/api/recommendations" + query);
    if (seq !== requestSeq) return payload;  // 丢弃过期响应，避免旧筛选覆盖新状态
    state.date = payload.meta.date;
    renderRecommendations(payload);
    return payload;
  }

  function adviceHtml(advice) {
    const cls = advice.action === "switch" ? "live-switch"
      : (advice.action === "switch-later" ? "live-later" : "live-stay");
    return [
      '<div class="live-head">',
      '<span class="live-action ' + cls + '" data-testid="live-action">' + esc(advice.actionLabel) + "</span>",
      '<span class="live-headline">' + esc(advice.headline) + "</span>",
      "</div>",
      '<p class="live-meta">' + esc(advice.matchup) + " · " + esc(advice.periodLabel) + " 剩 " + esc(advice.clock) +
        ' · 比分 <span class="live-score">' + esc(advice.scoreLabel) + "</span> · 分差 " + advice.margin +
        " · 势头 " + esc(advice.momentum) + " · 当前在看的比赛：" + esc(advice.watching) + "</p>",
      '<ul class="live-reasons">' + advice.reasons.map((reason) =>
        "<li>" + esc(reason) + "</li>").join("") + "</ul>",
      '<p class="live-meta">置信度 ' + esc(advice.confidence) + " · 场景 " + esc(advice.sceneId) +
        " · 建议签名 " + esc(advice.signature) + "（同一场景重复请求结果一致）</p>",
    ].join("");
  }

  async function loadScene(sceneId) {
    const payload = await api("/api/live-advice?scene=" + encodeURIComponent(sceneId));
    $("live-body").innerHTML = adviceHtml(payload.advice);
  }

  async function savePreferences(event) {
    event.preventDefault();
    const payload = {
      homeTeam: $("pref-home").value,
      starPlayer: $("pref-star").value,
      competition: $("pref-competition").value,
      timeWindow: $("pref-window").value,
      topN: $("pref-topn").value,
      onlyHomeTeam: $("pref-only-home").checked,
    };
    try {
      const body = await api("/api/preferences?viewer=" + encodeURIComponent(state.viewer), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      clearError();
      applyPrefs(body.preferences);
      toast("偏好已保存", true);
      await loadRecommendations();
    } catch (error) {
      const body = error.body || {};
      const message = (body.error || "保存失败") + "（已保留原值 " + (body.current != null ? body.current : "5") + "）";
      showError(body.error || "保存失败");
      toast(message);
      if (body.preferences) applyPrefs(body.preferences);
      $("pref-topn").value = String(body.current != null ? body.current : (state.prefs ? state.prefs.topN : 5));
    }
  }

  async function sendFeedback(gameId, action) {
    try {
      await api("/api/feedback?viewer=" + encodeURIComponent(state.viewer), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gameId: gameId, action: action, date: state.date }),
      });
      await loadRecommendations();
      const labels = { not_interested: "已标记不感兴趣", watched: "已标记已观看", clear: "已取消标记" };
      toast(labels[action] || "已更新反馈", action === "clear");
    } catch (error) {
      toast(error.message || "反馈提交失败");
    }
  }

  function setView(viewKey) {
    state.view = viewKey;
    markWindowButtons();
    loadRecommendations().catch((error) => toast(error.message || "筛选失败"));
  }

  function bind() {
    $("prefs-form").addEventListener("submit", savePreferences);
    $("pref-reset").addEventListener("click", async () => {
      try {
        const body = await api("/api/preferences?viewer=" + encodeURIComponent(state.viewer), {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ homeTeam: "", starPlayer: "", competition: "全部", timeWindow: "all",
                                 topN: 5, onlyHomeTeam: false }),
        });
        clearError();
        applyPrefs(body.preferences);
        await loadRecommendations();
        toast("已恢复默认偏好", true);
      } catch (error) {
        toast("恢复默认失败");
      }
    });
    $("date-select").addEventListener("change", (event) => {
      loadRecommendations(event.target.value).catch((error) => toast(error.message || "切换日期失败"));
    });
    $("window-seg").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-window]");
      if (!button) return;
      setView(button.dataset.window);
    });
    $("include-finished").addEventListener("click", () => {
      state.includeFinished = !state.includeFinished;
      $("include-finished").setAttribute("aria-pressed", state.includeFinished ? "true" : "false");
      loadRecommendations().catch((error) => toast(error.message || "切换筛选失败"));
    });
    $("prefs-jump").addEventListener("click", () => {
      const details = $("prefs-details");
      details.open = true;
      $("preferences-panel").scrollIntoView({ behavior: "smooth", block: "start" });
    });
    $("scene-select").addEventListener("change", (event) => { loadScene(event.target.value); });
    $("reco-list").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-action]");
      if (!button) return;
      if (button.dataset.action === "toggle-breakdown") {
        const panel = document.getElementById(button.getAttribute("aria-controls"));
        const open = button.getAttribute("aria-expanded") === "true";
        button.setAttribute("aria-expanded", open ? "false" : "true");
        button.classList.toggle("is-open", !open);
        if (panel) panel.hidden = open;
        return;
      }
      sendFeedback(button.dataset.game, button.dataset.action);
    });
  }

  async function init() {
    state.viewer = viewerId();
    bind();
    try {
      const meta = await api("/api/meta");
      state.meta = meta;
      fillStaticSelects(meta);
      const prefs = await api("/api/preferences?viewer=" + encodeURIComponent(state.viewer));
      applyPrefs(prefs.preferences);
      const scenes = await api("/api/live-scenes");
      state.scenes = scenes.items;
      optionList($("scene-select"), scenes.items.map((scene) => ({ value: scene.id, label: scene.label })), null);
      await loadRecommendations(meta.summary.currentDate);
      await loadScene(scenes.items[0].id);
      document.body.dataset.ready = "1";
    } catch (error) {
      toast("初始化失败：" + (error.message || "未知错误"));
    }
  }

  document.addEventListener("DOMContentLoaded", init);
  window.__NBA_ASSISTANT__ = state;
})();