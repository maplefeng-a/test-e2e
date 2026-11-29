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


def recommend(dataset, preferences: dict, date: str, feedback: dict[str, str]) -> dict:
    """计算某一天的推荐列表（含匹配数、TopN 截断与不足提示）。"""

    top_n = int(preferences["topN"])
    window_key = preferences.get("timeWindow", "all")
    only_home = bool(preferences.get("onlyHomeTeam"))
    home_team = preferences.get("homeTeam")

    games = dataset.games_on(date)
    candidates = [game for game in games if dataset.in_window(game, window_key)]
    if only_home and home_team:
        candidates = [game for game in candidates if home_team in (game["home"], game["away"])]

    cold_start = not (preferences.get("homeTeam") or preferences.get("starPlayer")
                      or only_home or window_key != "all"
                      or preferences.get("competition") not in (None, "", "全部"))

    scored = []
    for game in candidates:
        detail = score_game(dataset, game, preferences, feedback.get(game["id"]))
        item = dataset.describe(game)
        item["score"] = detail["score"]
        item["factors"] = detail["factors"]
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
        reasons.sort(key=lambda item: -item["delta"])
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
    if len(shown) < top_n:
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

    return {
        "items": shown,
        "meta": {
            "date": date,
            "topN": top_n,
            "matching": len(candidates),
            "shown": len(shown),
            "coldStart": cold_start,
            "window": window_key,
            "windowApplied": window_key != "all",
            "onlyHomeTeam": bool(only_home and home_team),
            "note": note,
            "totalGamesOnDate": len(games),
        },
        "feedbackItems": feedback_items,
    }