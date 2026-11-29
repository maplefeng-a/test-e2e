(function () {
  "use strict";

  const state = { viewer: null, meta: null, prefs: null, date: null, scenes: [], toastTimer: null };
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

  function fillStaticSelects(meta) {
    optionList($("pref-home"), meta.teams.map((team) => ({
      value: team.name, label: team.name + "（第" + team.rank + "，胜率 " + Math.round(team.winPct * 100) + "%）",
    })), "不限主队");
    optionList($("pref-star"), meta.stars.map((name) => ({ value: name, label: name })), "不限球星");
    optionList($("pref-competition"), meta.competitions.map((name) => ({ value: name, label: name })), null);
    optionList($("pref-window"), meta.timeWindows.map((item) => ({ value: item.key, label: item.label })), null);
    optionList($("date-select"), meta.summary.dates.map((date) => ({ value: date, label: date })), null);

    const counts = meta.summary.statusCounts;
    $("meta-chips").innerHTML = [
      "合成赛程 " + meta.summary.games + " 场",
      "未开始 " + counts.scheduled + " · 进行中 " + counts.live + " · 已结束 " + counts.final,
      "时区 " + meta.summary.timezone,
      "当前比赛日 " + meta.summary.currentDate,
    ].map((text) => '<li class="chip">' + esc(text) + "</li>").join("");
    $("tz-note").textContent = meta.summary.timezone;
  }

  function applyPrefs(prefs) {
    state.prefs = prefs;
    $("pref-home").value = prefs.homeTeam;
    $("pref-star").value = prefs.starPlayer;
    $("pref-competition").value = prefs.competition;
    $("pref-window").value = prefs.timeWindow;
    $("pref-topn").value = String(prefs.topN);
    $("pref-only-home").checked = Boolean(prefs.onlyHomeTeam);
    $("pref-saved").textContent =
      "当前保存：主队 " + (prefs.homeTeam || "不限") +
      " · 球星 " + (prefs.starPlayer || "不限") +
      " · 赛事 " + prefs.competition +
      " · 时段 " + windowLabel(prefs.timeWindow) +
      " · 条数 " + prefs.topN +
      (prefs.onlyHomeTeam ? " · 只看主队" : "");
  }

  function windowLabel(key) {
    const meta = state.meta;
    if (!meta) return key;
    const found = meta.timeWindows.find((item) => item.key === key);
    return found ? found.label : key;
  }

  function statusClass(status) {
    return "status status-" + status;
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
    const factors = item.factors.length
      ? '<div class="factor-list">' + item.factors.map((factor) =>
          '<span class="factor">' + esc(factor.label) + " +" + factor.delta + "</span>").join("") + "</div>"
      : "";
    const badge = item.feedback && item.feedback !== "none"
      ? '<span class="badge' + (item.feedback === "watched" ? " watched" : "") + '" data-testid="feedback-badge">' +
        esc(item.feedbackNote) + "</span>"
      : "";
    return [
      '<article class="card' + (item.feedback === "not_interested" ? " is-muted" : "") + '" data-game-id="' + esc(item.id) +
        '" data-testid="reco-card" data-score="' + item.score + '">',
      '<div class="card-head">',
      '<span class="' + statusClass(item.status) + '">' + esc(item.statusLabel) + "</span>",
      '<span class="tag">' + esc(item.competition) + "</span>",
      '<span class="tag">' + esc(item.broadcast) + "</span>",
      '<span class="score"><small>推荐分</small>' + item.score.toFixed(1) + "</span>",
      "</div>",
      '<h3 class="matchup">' + esc(item.away) + '<span class="vs">客</span>vs<span class="vs">主</span>' +
        esc(item.home) + "</h3>",
      '<div class="time-row"><span>开赛 ' + esc(item.tipoffLabel) + "</span>" +
        "<span>预计结束 " + esc(item.endLabel) + "</span>" + crossBadge + "</div>",
      live,
      factors,
      '<p class="reason"><span class="reason-label">推荐理由</span>' + esc(item.reasonText) + "</p>",
      badge,
      '<div class="card-actions">',
      '<button type="button" class="btn ghost" data-action="not_interested" data-game="' + esc(item.id) + '">不感兴趣</button>',
      '<button type="button" class="btn ghost" data-action="watched" data-game="' + esc(item.id) + '">已观看</button>',
      '<button type="button" class="btn ghost" data-action="clear" data-game="' + esc(item.id) + '">取消标记</button>',
      "</div>",
      "</article>",
    ].join("");
  }

  function renderRecommendations(payload) {
    const meta = payload.meta;
    const parts = [
      "比赛日 " + meta.date,
      "匹配 " + meta.matching + " 场",
      "显示 " + meta.shown + " 场",
      "TopN=" + meta.topN,
    ];
    if (meta.windowApplied) parts.push("时段 " + windowLabel(meta.window));
    if (meta.onlyHomeTeam) parts.push("只看主队");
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
    list.innerHTML = payload.items.length
      ? payload.items.map(cardHtml).join("")
      : '<p class="notice">当日没有匹配的比赛，试试调整偏好或换一个比赛日。</p>';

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

  async function loadRecommendations(date) {
    const target = date || state.date || (state.meta && state.meta.summary.currentDate);
    const query = "?viewer=" + encodeURIComponent(state.viewer) + "&date=" + encodeURIComponent(target);
    const payload = await api("/api/recommendations" + query);
    state.date = payload.meta.date;
    $("date-select").value = state.date;
    renderRecommendations(payload);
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
      renderRecommendations(body.recommendation);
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
      const body = await api("/api/feedback?viewer=" + encodeURIComponent(state.viewer), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gameId: gameId, action: action, date: state.date }),
      });
      renderRecommendations(body);
      const labels = { not_interested: "已标记不感兴趣", watched: "已标记已观看", clear: "已取消标记" };
      toast(labels[action] || "已更新反馈", action === "clear");
    } catch (error) {
      toast(error.message || "反馈提交失败");
    }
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
        renderRecommendations(body.recommendation);
        toast("已恢复默认偏好", true);
      } catch (error) {
        toast("恢复默认失败");
      }
    });
    $("date-select").addEventListener("change", (event) => { loadRecommendations(event.target.value); });
    $("scene-select").addEventListener("change", (event) => { loadScene(event.target.value); });
    $("reco-list").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-action]");
      if (!button) return;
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