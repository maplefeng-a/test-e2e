"""第 2 轮接口自测：榜单筛选（日期/快捷时段/含已结束）、评分明细、反馈负贡献、偏好隔离。

对应第 2 轮验收标准：A、B、C 组中可由接口判定的部分（G2 合成数据、筛选不改写偏好、合计一致等）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nba import recommend as recommend_module  # noqa: E402

DAYPAGE = "2026-11-29"


def rec(server, viewer="r2", date=DAYPAGE, window="all", include_finished=True):
    status, body = server.get(
        f"/api/recommendations?viewer={viewer}&date={date}"
        f"&window={window}&includeFinished={1 if include_finished else 0}"
    )
    assert status == 200, body
    return body


def tipoff_minutes(item) -> int:
    text = item["tipoff"][11:16]
    hour, minute = text.split(":")
    return int(hour) * 60 + int(minute)


def test_view_windows_filter_by_tipoff(server):
    """B1/B2：四个快捷时段各自给出声明区间内的比赛，且结果集互不相同。"""

    server.save_preferences("r2", topN=20)
    expect = {
        "all": ("不限时段", None, None),
        "pref": ("不限时段", None, None),
        "evening": ("今晚 19:00–23:30", 19 * 60, 23 * 60 + 30),
        "morning": ("明早 06:00–12:00", 6 * 60, 12 * 60),
    }
    results = {}
    for window, (label, start, end) in expect.items():
        body = rec(server, window=window)
        meta = body["meta"]
        assert meta["windowLabel"] == label, (window, meta["windowLabel"])
        results[window] = {item["id"] for item in body["items"]}
        for item in body["items"]:
            moment = tipoff_minutes(item)
            if start is None:
                continue
            assert start <= moment <= end, (window, item["id"], item["tipoffLabel"])

    assert results["evening"] == {"g-20261129-04", "g-20261129-05", "g-20261129-06",
                                  "g-20261129-07", "g-20261129-08"}
    assert results["morning"] == {"g-20261129-01", "g-20261129-02"}
    assert results["all"] == results["pref"]
    assert len({frozenset(ids) for ids in results.values()}) >= 2


def test_pref_window_view_follows_saved_preference(server):
    """B5：『按偏好』只读取已保存时段，不写回。"""

    server.save_preferences("prefview", timeWindow="19:00-23:30", topN=20)
    body = rec(server, viewer="prefview", window="pref")
    assert body["meta"]["windowKey"] == "19:00-23:30"
    ids = {item["id"] for item in body["items"]}
    assert ids == {"g-20261129-04", "g-20261129-05", "g-20261129-06",
                   "g-20261129-07", "g-20261129-08"}


def test_include_finished_toggle(server):
    """B3/B4：关闭「含已结束」后不再出现已结束场次；11-28 全为已结束时给出空结果。"""

    server.save_preferences("incl", topN=20)
    with_final = rec(server, viewer="incl")
    assert any(item["status"] == "final" for item in with_final["items"])

    without_final = rec(server, viewer="incl", include_finished=False)
    assert all(item["status"] != "final" for item in without_final["items"])
    assert without_final["meta"]["finishedHidden"] == with_final["meta"]["finishedOnDate"] == 1
    assert without_final["meta"]["matching"] == with_final["meta"]["matching"] - 1

    empty = rec(server, viewer="incl", date="2026-11-28", include_finished=False)
    assert empty["items"] == []
    assert empty["meta"]["matching"] == 0 and empty["meta"]["empty"] is True
    assert empty["meta"]["finishedHidden"] == 3

    restored = rec(server, viewer="incl", date="2026-11-28")
    assert len(restored["items"]) == 3


def test_filters_never_write_saved_preferences(server):
    """B5：连续切换筛选后，已保存偏好必须逐字段完全一致。"""

    server.save_preferences("guard2", homeTeam="北城飞鸟", starPlayer="林北",
                            competition="常规赛", timeWindow="19:00-23:30", topN=4,
                            onlyHomeTeam=False)
    _, before = server.get("/api/preferences?viewer=guard2")

    for date in ("2026-11-29", "2026-11-30", "2026-11-28"):
        for window in ("all", "evening", "morning", "pref"):
            for include_finished in (True, False):
                rec(server, viewer="guard2", date=date, window=window,
                    include_finished=include_finished)

    _, after = server.get("/api/preferences?viewer=guard2")
    assert after["preferences"] == before["preferences"]
    assert after["preferences"] == {
        "homeTeam": "北城飞鸟", "starPlayer": "林北", "competition": "常规赛",
        "timeWindow": "19:00-23:30", "topN": 4, "onlyHomeTeam": False,
    }


def test_invalid_window_and_flag_are_rejected(server):
    status, body = server.get("/api/recommendations?viewer=r2&window=yesterday")
    assert status == 400 and body["field"] == "window"

    status, body = server.get("/api/recommendations?viewer=r2&includeFinished=maybe")
    assert status == 400 and body["field"] == "includeFinished"


def test_breakdown_covers_all_factors_and_matches_card_score(server):
    """C1/C3/C4/C6：明细行 = 接口 factors 全集 + 热门项，合计与卡面同一精度。"""

    server.save_preferences("bd", homeTeam="北城飞鸟", starPlayer="林北",
                            competition="常规赛", timeWindow="all", topN=20)
    body = rec(server, viewer="bd")
    assert body["items"], "需要至少一张推荐卡"

    checked = 0
    for item in body["items"]:
        detail = item["breakdown"]
        keys = [row["key"] for row in detail["rows"]]
        assert keys == [factor["factor"] for factor in item["factors"]] + (
            ["popularity", "feedback"] if item["feedback"] != "none" else ["popularity"])
        assert detail["total"] == item["score"]
        assert item["scoreText"] == f"{item['score']:.1f}"
        assert len(item["scoreText"].split(".")[1]) == 1

        row_sum = round(sum(row["delta"] for row in detail["rows"]), 2)
        recomputed = round(sum(factor["delta"] for factor in item["factors"])
                           + item["popularity"] * recommend_module.POPULARITY_FACTOR, 1)
        assert recomputed == item["score"], item["id"]
        assert abs(row_sum - item["score"]) <= 0.1 + 1e-9, (item["id"], row_sum, item["score"])

        for row in detail["rows"]:
            assert row["label"] and row["text"], row
        checked += 1
    assert checked == len(body["items"])


def test_every_base_factor_appears_on_some_card(server):
    """C3/C6：分项全集（18/12/10/8/15/10/6）都能在明细中追溯到，且与代码常量一致。"""

    server.save_preferences("allfac", topN=20, homeTeam="北城飞鸟", starPlayer="林北",
                            competition="常规赛")
    seen = {}
    for date in ("2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02"):
        for item in rec(server, viewer="allfac", date=date)["items"]:
            for row in item["breakdown"]["rows"]:
                seen.setdefault(row["key"], row["delta"])

    expected = {
        "strong_matchup": 18.0, "close_record": 12.0, "star_playing": 10.0,
        "win_streak": 8.0, "favorite_team": 15.0, "favorite_star": 10.0,
        "competition_match": 6.0,
    }
    assert {key: seen[key] for key in expected} == expected
    assert recommend_module.WEIGHTS == expected
    assert recommend_module.POPULARITY_FACTOR == 0.15
    assert recommend_module.FEEDBACK_PENALTY == {"not_interested": -60.0, "watched": -25.0}


def test_feedback_penalty_visible_and_score_drops(server):
    """C5：不感兴趣 −60.0、已观看 −25.0、取消后恢复；明细行与卡面同步变化。"""

    server.save_preferences("pen", topN=20)
    first = rec(server, viewer="pen")["items"][0]
    game_id, base_score = first["id"], first["score"]
    assert not any(row["key"] == "feedback" for row in first["breakdown"]["rows"])

    status, body = server.post("/api/feedback?viewer=pen",
                               {"gameId": game_id, "action": "not_interested", "date": DAYPAGE})
    assert status == 200
    marked = next(item for item in body["items"] if item["id"] == game_id)
    penalty = next(row for row in marked["breakdown"]["rows"] if row["key"] == "feedback")
    assert penalty["delta"] == -60.0
    assert round(base_score - marked["score"], 1) == 60.0
    assert marked["scoreText"] == f"{marked['score']:.1f}"

    status, body = server.post("/api/feedback?viewer=pen",
                               {"gameId": game_id, "action": "watched", "date": DAYPAGE})
    assert status == 200
    watched = next(item for item in body["items"] if item["id"] == game_id)
    penalty = next(row for row in watched["breakdown"]["rows"] if row["key"] == "feedback")
    assert penalty["delta"] == -25.0
    assert round(base_score - watched["score"], 1) == 25.0

    status, body = server.post("/api/feedback?viewer=pen",
                               {"gameId": game_id, "action": "clear", "date": DAYPAGE})
    assert status == 200
    cleared = next(item for item in body["items"] if item["id"] == game_id)
    assert not any(row["key"] == "feedback" for row in cleared["breakdown"]["rows"])
    assert cleared["score"] == base_score


def test_meta_exposes_view_windows(server):
    """B2：界面四个快捷时段与声明区间由接口给出，前端不写死。"""

    _, meta = server.get("/api/meta")
    assert [item["key"] for item in meta["viewWindows"]] == ["all", "pref", "evening", "morning"]
    details = {item["key"]: item["detail"] for item in meta["viewWindows"]}
    assert details["all"] == "不限时段"
    assert "19:00–23:30" in details["evening"]
    assert "06:00–12:00" in details["morning"]
    assert json.dumps(meta["summary"]["statusCounts"], ensure_ascii=False)
