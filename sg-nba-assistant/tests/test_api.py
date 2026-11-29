"""HTTP 接口自测：默认 TopN、边界、保存/刷新、重启保留、反馈重算、时段与实时建议。"""

from __future__ import annotations

import json

import pytest

INVALID_TOPN = ["0", "21", "-1", "", "abc", "5.5", "123456789012345678901"]


def test_health_and_meta(server):
    status, body = server.get("/api/health")
    assert status == 200 and body["ok"] is True
    assert body["games"] >= 12
    assert body["statusCounts"]["live"] >= 1

    status, meta = server.get("/api/meta")
    assert status == 200
    assert len(meta["teams"]) == 16 and len(meta["stars"]) == 16
    assert {"常规赛", "季中锦标赛", "季后赛"} <= set(meta["competitions"])
    assert any(item["key"] == "22:00-02:00" for item in meta["timeWindows"])


def test_homepage_is_served(server):
    import urllib.request

    with urllib.request.urlopen(server.url("/"), timeout=10) as response:
        assert response.status == 200
        assert response.headers["Content-Type"].startswith("text/html")
        html = response.read().decode("utf-8")
    assert "NBA 观赛助手" in html and "prefs-form" in html


def test_default_topn_is_five_for_new_viewer(server):
    status, body = server.get("/api/preferences?viewer=fresh-user")
    assert status == 200
    assert body["preferences"]["topN"] == 5
    result = server.recommendations("fresh-user")
    assert result["meta"]["topN"] == 5
    assert len(result["items"]) == 5


def test_topn_boundaries_one_and_twenty(server):
    status, _ = server.save_preferences("bound", topN="1")
    assert status == 200
    assert len(server.recommendations("bound")["items"]) == 1

    status, _ = server.save_preferences("bound", topN=20)
    assert status == 200
    result = server.recommendations("bound")
    assert len(result["items"]) == min(20, result["meta"]["matching"]) == 8


@pytest.mark.parametrize("raw", INVALID_TOPN)
def test_invalid_topn_is_rejected_and_keeps_original(server, raw):
    server.save_preferences("guard", topN=5)
    status, body = server.save_preferences("guard", topN=raw)
    assert status == 400, body
    assert body["field"] == "topN"
    assert "1–20" in body["error"]
    assert body["current"] == 5
    assert body["preferences"]["topN"] == 5

    result = server.recommendations("guard")
    assert result["meta"]["topN"] == 5
    assert len(result["items"]) == 5


def test_saved_preferences_survive_reload_and_restart(server):
    status, body = server.save_preferences(
        "persist", homeTeam="北城飞鸟", starPlayer="林北", competition="季中锦标赛",
        timeWindow="22:00-02:00", topN=7, onlyHomeTeam=False,
    )
    assert status == 200, body

    # 刷新页面：重新读取偏好
    _, read_back = server.get("/api/preferences?viewer=persist")
    assert read_back["preferences"] == {
        "homeTeam": "北城飞鸟", "starPlayer": "林北", "competition": "季中锦标赛",
        "timeWindow": "22:00-02:00", "topN": 7, "onlyHomeTeam": False,
    }

    # 重启进程：同一数据库文件，偏好必须原样恢复
    server.stop()
    server.start()
    _, after_restart = server.get("/api/preferences?viewer=persist")
    assert after_restart["preferences"]["topN"] == 7
    assert after_restart["preferences"]["homeTeam"] == "北城飞鸟"
    assert after_restart["preferences"]["timeWindow"] == "22:00-02:00"


def test_feedback_recomputes_and_persists(server):
    before = server.recommendations("fb")
    top = before["items"][0]
    top_score = top["score"]

    status, body = server.post("/api/feedback?viewer=fb",
                               {"gameId": top["id"], "action": "not_interested", "date": "2026-11-29"})
    assert status == 200, body
    after = {item["id"]: item for item in body["items"]}
    if top["id"] in after:  # 降权后仍在 TopN 内：分数必须下降且带标记
        assert after[top["id"]]["score"] < top_score
        assert after[top["id"]]["feedbackNote"] == "已标记不感兴趣"
        assert body["items"][-1]["id"] == top["id"]
    # 被降权移出 TopN 时，仍必须出现在「已反馈标记」里
    assert body["feedbackItems"][0]["id"] == top["id"]
    scores = [item["score"] for item in body["items"]]
    assert scores == sorted(scores, reverse=True)

    second = server.recommendations("fb")["items"][1]
    status, body2 = server.post("/api/feedback?viewer=fb",
                                {"gameId": second["id"], "action": "watched", "date": "2026-11-29"})
    assert status == 200
    marked = {item["id"]: item for item in body2["items"]}
    if second["id"] in marked:  # 已观看仅小幅降权，通常仍在列表内
        assert marked[second["id"]]["feedback"] == "watched"
    assert second["id"] in {item["id"] for item in body2["feedbackItems"]}

    # 刷新后仍然保留
    refreshed = server.recommendations("fb")
    refreshed_feedback = {item["id"]: item["action"] for item in refreshed["feedbackItems"]}
    assert refreshed_feedback[top["id"]] == "not_interested"
    assert refreshed_feedback[second["id"]] == "watched"

    # 重启后仍然保留
    server.stop()
    server.start()
    restarted = server.recommendations("fb")
    assert {item["id"] for item in restarted["feedbackItems"]} >= {top["id"], second["id"]}

    status, body3 = server.post("/api/feedback?viewer=fb", {"gameId": top["id"], "action": "clear"})
    assert status == 200
    assert all(item["id"] != top["id"] for item in body3["feedbackItems"])


def test_time_window_filtering_and_topn_cap(server):
    server.save_preferences("window", timeWindow="22:00-02:00", topN=20)
    midnight = server.recommendations("window")
    ids = {item["id"] for item in midnight["items"]}
    assert ids == {"g-20261129-06", "g-20261129-07", "g-20261129-08"}
    late = next(item for item in midnight["items"] if item["id"] == "g-20261129-08")
    assert late["crossMidnight"] is True and late["endLabel"] == "01:40"

    server.save_preferences("window", timeWindow="09:00-11:00", topN=20)
    morning = server.recommendations("window")
    assert {item["id"] for item in morning["items"]} == {"g-20261129-01", "g-20261129-02"}

    server.save_preferences("window", timeWindow="22:00-02:00", topN=1)
    assert len(server.recommendations("window")["items"]) == 1


def test_shortfall_and_only_home_team(server):
    server.save_preferences("short", topN=10)
    result = server.recommendations("short", "2026-12-02")
    assert len(result["items"]) == 3
    assert "按实际匹配显示" in result["meta"]["note"]

    server.save_preferences("short", topN=10, homeTeam="北城飞鸟", onlyHomeTeam=True)
    filtered = server.recommendations("short", "2026-12-02")
    assert len(filtered["items"]) == 1
    assert filtered["meta"]["note"]


def test_live_scenes_and_reproducible_advice(server):
    status, scenes = server.get("/api/live-scenes")
    assert status == 200 and len(scenes["items"]) >= 2

    status, body = server.get("/api/live-advice?scene=clutch-q4")
    assert status == 200
    advice = body["advice"]
    assert advice["action"] == "switch" and advice["clutch"] is True
    assert advice["margin"] <= 5 and advice["period"] == 4

    status, compare = server.get("/api/live-advice?scene=clutch-q4&compare=1")
    assert status == 200 and compare["identical"] is True
    assert compare["first"] == compare["second"] == advice

    status, other = server.get("/api/live-advice?scene=blowout-q3")
    assert other["advice"]["action"] == "stay"
    assert other["advice"]["signature"] != advice["signature"]


def test_unknown_inputs_return_errors_not_crashes(server):
    status, body = server.get("/api/recommendations?viewer=tester&date=2030-01-01")
    assert status == 400 and "不在合成赛程中" in body["error"]

    status, body = server.get("/api/live-advice?scene=does-not-exist")
    assert status == 404

    status, body = server.post("/api/feedback?viewer=tester", {"gameId": "nope", "action": "watched"})
    assert status == 400 and body["field"] == "gameId"

    status, body = server.post("/api/feedback?viewer=tester", {"gameId": "g-20261129-01", "action": "?"})
    assert status == 400 and body["field"] == "action"

    status, body = server.put("/api/preferences?viewer=bad%20viewer", {"topN": 5})
    assert status == 400


def test_viewer_isolation(server):
    server.save_preferences("alice", topN=3)
    server.save_preferences("bob", topN=9)
    assert server.recommendations("alice")["meta"]["topN"] == 3
    assert server.recommendations("bob")["meta"]["topN"] == 9
    assert len(server.recommendations("alice")["items"]) == 3


def test_static_assets_are_served(server):
    import urllib.request

    for path, marker in [("/static/app.css", "--accent"), ("/static/app.js", "__NBA_ASSISTANT__")]:
        with urllib.request.urlopen(server.url(path), timeout=10) as response:
            assert response.status == 200
            assert marker in response.read().decode("utf-8")

    with pytest.raises(Exception):
        urllib.request.urlopen(server.url("/static/../server.py"), timeout=10)