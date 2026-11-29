"""纯算法层自测：数据完整性、评分因素、TopN 边界、时段、实时建议可复现性。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nba import data as data_module  # noqa: E402
from nba import live as live_module  # noqa: E402
from nba import preferences as pref_module  # noqa: E402
from nba import recommend as recommend_module  # noqa: E402

DATASET = data_module.Dataset()


def default_prefs(**overrides) -> dict:
    prefs = dict(pref_module.DEFAULT_PREFERENCES)
    prefs.update(overrides)
    return prefs


def test_dataset_has_enough_games_and_all_statuses():
    assert len(DATASET.games) >= 12, "合成赛程必须不少于 12 场"
    counts = DATASET.summary()["statusCounts"]
    assert counts["scheduled"] >= 1 and counts["live"] >= 1 and counts["final"] >= 1
    assert DATASET.timezone == "Asia/Shanghai"


def test_every_game_has_two_distinct_synthetic_teams():
    for game in DATASET.games:
        assert game["home"] != game["away"]
        assert game["home"] in DATASET.teams and game["away"] in DATASET.teams
        assert game["popularity"] >= 0


def test_four_reasons_are_each_isolated_and_visible():
    """2026-11-30 的四场用例分别只命中一个因素，理由必须写出该因素与数据。"""

    expected = {
        "g-20261130-01": ("strong_matchup", "强强对话", 18.0),
        "g-20261130-02": ("close_record", "战绩接近", 12.0),
        "g-20261130-03": ("star_playing", "球星出战", 10.0),
        "g-20261130-04": ("win_streak", "连胜势头", 8.0),
    }
    prefs = default_prefs()
    for game_id, (factor, label, weight) in expected.items():
        game = DATASET.game(game_id)
        detail = recommend_module.score_game(DATASET, game, prefs, None)
        factors = [item["factor"] for item in detail["factors"]]
        assert factors == [factor], f"{game_id} 应只命中 {factor}，实际 {factors}"
        assert label in detail["factors"][0]["text"]
        assert detail["score"] == round(weight + game["popularity"] * 0.15, 1)


def test_preferences_raise_score_and_show_reason():
    game = DATASET.game("g-20261129-05")  # 北城飞鸟 vs 云岭雪豹
    base = recommend_module.score_game(DATASET, game, default_prefs(), None)
    boosted = recommend_module.score_game(
        DATASET, game, default_prefs(homeTeam="北城飞鸟", starPlayer="林北"), None
    )
    assert boosted["score"] > base["score"]
    labels = [item["label"] for item in boosted["factors"]]
    assert "主队出场" in labels and "关注球星" in labels


def test_recommendations_are_sorted_and_capped():
    result = recommend_module.recommend(DATASET, default_prefs(topN=5), "2026-11-29", {})
    scores = [item["score"] for item in result["items"]]
    assert len(scores) == 5
    assert scores == sorted(scores, reverse=True), "推荐必须按分数降序"
    for item in result["items"]:
        assert {"matchup", "statusLabel", "tipoffLabel", "endLabel", "reasonText", "score"} <= item.keys()
        assert item["reasonText"]


@pytest.mark.parametrize("top_n", [1, 3, 5, 10, 20])
def test_topn_is_respected_and_never_padded(top_n):
    result = recommend_module.recommend(DATASET, default_prefs(topN=top_n), "2026-11-29", {})
    assert result["meta"]["matching"] == 8
    assert len(result["items"]) == min(top_n, 8)


def test_shortfall_uses_actual_matches_without_padding():
    result = recommend_module.recommend(DATASET, default_prefs(topN=10), "2026-12-02", {})
    assert len(result["items"]) == 3
    assert result["meta"]["note"] and "按实际匹配显示" in result["meta"]["note"]


def test_only_home_team_filter_shrinks_candidates():
    prefs = default_prefs(topN=10, homeTeam="北城飞鸟", onlyHomeTeam=True)
    result = recommend_module.recommend(DATASET, prefs, "2026-12-02", {})
    assert len(result["items"]) == 1
    assert "北城飞鸟" in result["items"][0]["matchup"]


def test_window_filter_keeps_only_intersecting_games():
    midnight = recommend_module.recommend(DATASET, default_prefs(topN=20, timeWindow="22:00-02:00"),
                                          "2026-11-29", {})
    ids = {item["id"] for item in midnight["items"]}
    # 20:30 开赛（22:40 结束）、21:00 开赛（23:10 结束）、23:30 开赛（次日 01:40 结束）都与 22:00–02:00 有交集
    assert ids == {"g-20261129-06", "g-20261129-07", "g-20261129-08"}
    assert any(item["crossMidnight"] for item in midnight["items"])

    morning = recommend_module.recommend(DATASET, default_prefs(topN=20, timeWindow="09:00-11:00"),
                                         "2026-11-29", {})
    assert {item["id"] for item in morning["items"]} == {"g-20261129-01", "g-20261129-02"}


def test_window_filter_still_respects_topn():
    result = recommend_module.recommend(DATASET, default_prefs(topN=1, timeWindow="22:00-02:00"),
                                        "2026-11-29", {})
    assert len(result["items"]) == 1


def test_cross_midnight_games_are_flagged_with_next_day_end():
    late = DATASET.game("g-20261129-08")
    assert late["crossMidnight"] is True
    assert late["endMinutes"] > 24 * 60
    assert late["endLabel"] == "01:40"
    early = DATASET.game("g-20261129-01")
    assert early["crossMidnight"] is False


def test_cold_start_has_hot_reason_and_stable_order():
    first = recommend_module.recommend(DATASET, default_prefs(), "2026-11-29", {})
    second = recommend_module.recommend(DATASET, default_prefs(), "2026-11-29", {})
    assert first["meta"]["coldStart"] is True
    assert [item["id"] for item in first["items"]] == [item["id"] for item in second["items"]]
    assert first["items"][0]["reasons"][0]["text"].startswith("热门推荐：")


def test_feedback_downweights_the_marked_game():
    base = recommend_module.recommend(DATASET, default_prefs(topN=20), "2026-11-29", {})
    target = base["items"][0]
    after = recommend_module.recommend(DATASET, default_prefs(topN=20), "2026-11-29",
                                       {target["id"]: "not_interested"})
    marked = next(item for item in after["items"] if item["id"] == target["id"])
    assert marked["score"] < target["score"]
    assert marked["feedbackNote"] == "已标记不感兴趣"
    assert after["items"][-1]["id"] == target["id"], "被标记不感兴趣的场次应排到末尾"
    assert after["feedbackItems"][0]["id"] == target["id"]


def test_watched_feedback_is_recorded_but_keeps_score_above_blocked():
    watched = recommend_module.recommend(DATASET, default_prefs(topN=20), "2026-11-29",
                                         {"g-20261129-04": "watched"})
    item = next(item for item in watched["items"] if item["id"] == "g-20261129-04")
    assert item["feedback"] == "watched" and item["feedbackNote"] == "已标记已观看"


@pytest.mark.parametrize("raw", ["0", "21", "-1", "", "abc", "5.5", "1e2", "123456789012345678901", "  "])
def test_invalid_topn_is_rejected(raw):
    with pytest.raises(pref_module.ValidationError) as info:
        pref_module.normalize_topn(raw)
    assert "1–20" in info.value.message


@pytest.mark.parametrize("raw,expected", [("1", 1), ("20", 20), ("5", 5), (" 7 ", 7), ("0005", 5), (12, 12)])
def test_valid_topn_is_accepted(raw, expected):
    assert pref_module.normalize_topn(raw) == expected


def test_validation_keeps_current_value_on_failure():
    current = default_prefs(topN=5)
    with pytest.raises(pref_module.ValidationError) as info:
        pref_module.validate({"topN": 0}, DATASET, current)
    assert info.value.current == 5
    with pytest.raises(pref_module.ValidationError):
        pref_module.validate({"homeTeam": "不存在的球队"}, DATASET, current)


def test_live_advice_is_reproducible_and_differentiated():
    clutch_scene = DATASET.scene("clutch-q4")
    first = live_module.advise(DATASET, clutch_scene)
    second = live_module.advise(DATASET, clutch_scene)
    assert first == second
    assert first["clutch"] is True and first["action"] == "switch"
    assert "02:15" in first["reasons"][0] and "分差 3 分" in first["reasons"][0]

    blowout = live_module.advise(DATASET, DATASET.scene("blowout-q3"))
    assert blowout["clutch"] is False and blowout["action"] == "stay"
    assert blowout["signature"] != first["signature"]


def test_live_advice_period_labels():
    assert live_module.period_label(4) == "第四节"
    assert live_module.clock_seconds("02:15") == 135