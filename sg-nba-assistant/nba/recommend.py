"""每日推荐：按日期 + 偏好 + 反馈计算分数并给出可解释理由。

评分全部来自固定数据，不含随机项，因此同一份数据 + 同一组偏好必然得到同一顺序。
"""

from __future__ import annotations

WEIGHTS = {
    "strong_matchup": 18.0,
    "close_record": 12.0,
    "star_playing": 10.0,
    "win_streak": 8.0,
    "favorite_team": 15.0,
    "favorite_star": 10.0,
    "competition_match": 6.0,
}
POPULARITY_FACTOR = 0.15
FEEDBACK_PENALTY = {"not_interested": -60.0, "watched": -25.0}
FEEDBACK_LABELS = {"not_interested": "已标记不感兴趣", "watched": "已标记已观看"}
TOP_RANK = 4
CLOSE_RECORD_GAP = 0.05
STREAK_THRESHOLD = 3


def _factor(factor: str, text: str) -> dict:
    return {"factor": factor, "label": FACTOR_LABELS[factor], "text": text, "delta": WEIGHTS[factor]}


FACTOR_LABELS = {
    "strong_matchup": "强强对话",
    "close_record": "战绩接近",
    "star_playing": "球星出战",
    "win_streak": "连胜势头",
    "favorite_team": "主队出场",
    "favorite_star": "关注球星",
    "competition_match": "赛事命中",
    "hot": "热门关注",
}


def _fmt_pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def score_game(dataset, game: dict, preferences: dict, feedback: str | None) -> dict:
    """返回单场比赛的评分明细。"""

    home, away = game["home"], game["away"]
    home_team, away_team = dataset.teams[home], dataset.teams[away]
    factors: list[dict] = []

    if home_team["rank"] <= TOP_RANK and away_team["rank"] <= TOP_RANK:
        factors.append(
            _factor(
                "strong_matchup",
                f"强强对话：{home}（第{home_team['rank']}，胜率 {_fmt_pct(home_team['winPct'])}）"
                f"对 {away}（第{away_team['rank']}，胜率 {_fmt_pct(away_team['winPct'])}），双方均在前四",
            )
        )

    gap = round(abs(home_team["winPct"] - away_team["winPct"]), 4)
    if gap <= CLOSE_RECORD_GAP:
        factors.append(
            _factor(
                "close_record",
                f"战绩接近：胜率仅差 {gap * 100:.0f} 个百分点"
                f"（{_fmt_pct(home_team['winPct'])} vs {_fmt_pct(away_team['winPct'])}）",
            )
        )

    playing = [star["name"] for star in game["stars"] if star["status"] == "出战"]
    if playing:
        factors.append(_factor("star_playing", f"球星出战：{'、'.join(playing)} 进入首发名单"))

    for team in (home_team, away_team):
        if team["streak"] >= STREAK_THRESHOLD:
            name = home if team is home_team else away
            factors.append(_factor("win_streak", f"连胜势头：{name} 正处在 {team['streak']} 连胜"))
            break

    if preferences.get("homeTeam") and preferences["homeTeam"] in (home, away):
        factors.append(_factor("favorite_team", f"主队出场：关注的 {preferences['homeTeam']} 本场出战"))

    wanted_star = preferences.get("starPlayer")
    if wanted_star and wanted_star in playing:
        factors.append(_factor("favorite_star", f"关注球星：{wanted_star} 本场出战"))

    if preferences.get("competition") not in (None, "", "全部") and preferences["competition"] == game["competition"]:
        factors.append(_factor("competition_match", f"赛事命中：{game['competition']}"))

    total = sum(item["delta"] for item in factors)
    total += game["popularity"] * POPULARITY_FACTOR
    feedback_note = None
    if feedback in FEEDBACK_PENALTY:
        total += FEEDBACK_PENALTY[feedback]
        feedback_note = FEEDBACK_LABELS[feedback]

    return {"score": round(total, 1), "factors": factors, "feedback": feedback, "feedbackNote": feedback_note}


def build_breakdown(game: dict, factors: list[dict], feedback: str | None, score: float) -> dict:
    """把一场比赛的实际计分行整理成可展开明细（与卡面分数同一精度）。"""

    rows = [
        {"key": item["factor"], "label": item["label"], "delta": item["delta"], "text": item["text"], "kind": "base"}
        for item in factors
    ]
    rows.append(
        {
            "key": "popularity",
            "label": FACTOR_LABELS["hot"],
            "delta": round(game["popularity"] * POPULARITY_FACTOR, 2),
            "text": f"关注度 {game['popularity']}/100 × 系数 {POPULARITY_FACTOR} · {game['broadcast']}",
            "kind": "popularity",
        }
    )
    if feedback in FEEDBACK_PENALTY:
        rows.append(
            {
                "key": "feedback",
                "label": "反馈扣分",
                "delta": FEEDBACK_PENALTY[feedback],
                "text": f"{FEEDBACK_LABELS[feedback]}，直接扣 {abs(FEEDBACK_PENALTY[feedback]):.1f} 分",
                "kind": "feedback",
            }
        )
    return {"rows": rows, "total": score, "formula": "合计 = round(Σ分项 + 关注度×0.15 + 反馈扣分, 1)"}


def recommend(dataset, preferences: dict, date: str, feedback: dict[str, str],
              view: str | None = None, include_finished: bool = True,
              window_mode: str = "overlap") -> dict:
    """计算某一天的推荐列表（含匹配数、TopN 截断与不足提示）。

    view/include_finished 只影响本次榜单结果，不写回任何已保存偏好。
    window_mode="overlap" 沿用第 1 轮「可观看时段」口径；"tipoff" 按开赛时间落点判定。
    """

    top_n = int(preferences["topN"])
    only_home = bool(preferences.get("onlyHomeTeam"))
    home_team = preferences.get("homeTeam")
    page_view = view if view is not None else "pref"
    resolved = dataset.resolve_view(page_view, preferences.get("timeWindow", "all"))
    window_key = resolved["windowKey"]

    games = dataset.games_on(date)
    if window_mode == "tipoff":
        windowed = [game for game in games if dataset.tipoff_in_window(game, window_key)]
    else:
        windowed = [game for game in games if dataset.in_window(game, window_key)]
    candidates = [game for game in windowed if include_finished or game["status"] != "final"]
    if only_home and home_team:
        candidates = [game for game in candidates if home_team in (game["home"], game["away"])]

    cold_start = not (preferences.get("homeTeam") or preferences.get("starPlayer")
                      or only_home or preferences.get("timeWindow", "all") != "all"
                      or preferences.get("competition") not in (None, "", "全部"))

    scored = []
    for game in candidates:
        detail = score_game(dataset, game, preferences, feedback.get(game["id"]))
        item = dataset.describe(game)
        item["score"] = detail["score"]
        item["scoreText"] = f"{detail['score']:.1f}"
        item["factors"] = detail["factors"]
        item["breakdown"] = build_breakdown(game, detail["factors"], feedback.get(game["id"]), detail["score"])
        item["feedback"] = detail["feedback"] or "none"
        item["feedbackNote"] = detail["feedbackNote"]
        reasons = [dict(factor) for factor in detail["factors"]]
        hot = {
            "factor": "hot",
            "label": FACTOR_LABELS["hot"],
            "text": (
                f"热门推荐：关注度 {game['popularity']}/100，{game['broadcast']}"
                if cold_start
                else f"热门关注：关注度 {game['popularity']}/100 · {game['broadcast']}"
            ),
            "delta": round(game["popularity"] * POPULARITY_FACTOR, 1),
        }
        reasons.sort(key=lambda entry: -entry["delta"])
        if cold_start:
            reasons.insert(0, hot)
        else:
            reasons.append(hot)
        item["reasons"] = reasons[:4]
        item["reasonText"] = "；".join(reason["text"] for reason in item["reasons"])
        scored.append(item)

    scored.sort(key=lambda item: (-item["score"], item["tipoff"], item["id"]))
    shown = scored[:top_n]

    note = None
    if 0 < len(shown) < top_n:
        note = f"当日仅匹配 {len(shown)} 场，按实际匹配显示（TopN={top_n}）"

    feedback_items = []
    for game in games:
        action = feedback.get(game["id"])
        if action:
            feedback_items.append(
                {
                    "id": game["id"],
                    "matchup": f"{game['away']} vs {game['home']}",
                    "action": action,
                    "label": FEEDBACK_LABELS[action],
                }
            )

    finished_hidden = 0
    if not include_finished:
        finished_hidden = sum(1 for game in windowed if game["status"] == "final")

    return {
        "items": shown,
        "meta": {
            "date": date,
            "topN": top_n,
            "matching": len(candidates),
            "shown": len(shown),
            "coldStart": cold_start,
            "window": window_key,
            "windowView": page_view,
            "windowKey": window_key,
            "windowLabel": resolved["label"],
            "windowRange": {
                "startMinutes": resolved["startMinutes"],
                "endMinutes": resolved["endMinutes"],
                "crossMidnight": resolved["crossMidnight"],
            },
            "windowApplied": window_key != "all",
            "windowMode": window_mode,
            "includeFinished": bool(include_finished),
            "finishedOnDate": sum(1 for game in games if game["status"] == "final"),
            "finishedHidden": finished_hidden,
            "empty": not candidates,
            "onlyHomeTeam": bool(only_home and home_team),
            "note": note,
            "totalGamesOnDate": len(games),
        },
        "feedbackItems": feedback_items,
    }
