"""第 2 轮浏览器自测：首屏优先级与四视口、榜单筛选、评分明细与反馈负贡献、回归。

对应第 2 轮验收标准 A1–A5 / B1–B7 / C1–C6 / R1–R2，截图写入 evidence/round2/<条目ID>/。
每个断言都基于真实启动的 server.py 与真实 Chromium，视口截图取自页面顶部（scrollY=0）。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

sync_api = pytest.importorskip("playwright.sync_api", reason="未安装 playwright，跳过浏览器自测")
from playwright.sync_api import expect  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence" / "round2"
STATUS_LABELS = {"未开始", "进行中", "已结束"}
VIEW_PORTS = [(1440, 900), (705, 900), (390, 844), (360, 800)]
DAYPAGE = "2026-11-29"


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as playwright:
        instance = playwright.chromium.launch(args=["--disable-dev-shm-usage", "--no-sandbox"])
        try:
            yield instance
        finally:
            instance.close()


def open_page(browser, server, viewer, width=1440, height=900):
    context = browser.new_context(viewport={"width": width, "height": height}, locale="zh-CN")
    page = context.new_page()
    page.set_default_timeout(15000)
    page.goto(server.url(f"/?viewer={viewer}"), wait_until="domcontentloaded")
    page.wait_for_selector("body[data-ready='1']")
    page.wait_for_timeout(120)
    page.evaluate("window.scrollTo(0, 0)")
    return context, page


def shot(page, group, name):
    folder = EVIDENCE / group
    folder.mkdir(parents=True, exist_ok=True)
    page.evaluate("window.scrollTo(0, 0)")
    page.screenshot(path=str(folder / f"{group}-{name}.png"))


def write_json(group, name, payload):
    folder = EVIDENCE / group
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{group}-{name}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def wait_list_change(page, action):
    before = page.locator("[data-testid='reco-list']").inner_html()
    action()
    page.wait_for_function(
        "previous => document.querySelector('[data-testid=reco-list]').innerHTML !== previous",
        arg=before,
    )
    page.wait_for_timeout(60)


def wait_note(page, text):
    page.wait_for_function(
        "expected => document.querySelector('[data-testid=filter-note]')"
        ".textContent.includes(expected)",
        arg=text,
    )
    page.wait_for_timeout(60)


def card_ids(page):
    return page.eval_on_selector_all(
        "[data-testid='reco-card']", "nodes => nodes.map(n => n.dataset.gameId)")


def first_card_info(page):
    card = page.locator("[data-testid='reco-card']").first
    return {
        "ids": card_ids(page),
        "gameId": card.get_attribute("data-game-id"),
        "score": card.get_attribute("data-score"),
        "scoreText": card.locator("[data-testid='card-score']").inner_text(),
        "matchup": card.locator("[data-testid='card-matchup']").inner_text(),
        "status": card.locator("[data-testid='card-status']").inner_text(),
        "time": card.locator("[data-testid='card-time']").inner_text(),
        "box": card.bounding_box(),
    }


def scroll_metrics(page):
    return page.evaluate(
        """() => ({
            scrollY: window.scrollY,
            innerWidth: window.innerWidth,
            docScrollWidth: document.documentElement.scrollWidth,
            bodyScrollWidth: document.body.scrollWidth,
        })""")


def rec(server, viewer, date=DAYPAGE, window="all", include_finished=True):
    query = (f"/api/recommendations?viewer={viewer}&date={date}"
             f"&window={window}&includeFinished={1 if include_finished else 0}")
    status, body = server.get(query)
    assert status == 200, body
    return body


def prefs_of(server, viewer):
    status, body = server.get(f"/api/preferences?viewer={viewer}")
    assert status == 200, body
    return body["preferences"]


# --------------------------------------------------------------- 必验项 1：首屏
def test_a1_filters_and_cards_come_before_preferences(browser, server):
    """A1：main 下先推荐区后偏好面板；偏好面板在首卡之后且默认折叠。"""

    details = {}
    for width, height in [(1440, 900), (705, 900)]:
        context, page = open_page(browser, server, f"a1-{width}", width, height)
        try:
            order = page.evaluate(
                "Array.from(document.querySelectorAll('main > section')).map(s => s.id)")
            assert order == ["reco-section", "preferences-panel", "live-panel"], order

            filter_first = page.evaluate(
                """() => {
                  const filter = document.querySelector('[data-testid=filterbar]');
                  const card = document.querySelector('[data-testid=reco-card]');
                  const prefs = document.getElementById('preferences-panel');
                  return {
                    filterBeforePrefs: Boolean(filter.compareDocumentPosition(prefs)
                        & Node.DOCUMENT_POSITION_FOLLOWING),
                    cardBeforePrefs: Boolean(card.compareDocumentPosition(prefs)
                        & Node.DOCUMENT_POSITION_FOLLOWING),
                    cardBeforeForm: Boolean(card.compareDocumentPosition(
                        document.getElementById('prefs-form')) & Node.DOCUMENT_POSITION_FOLLOWING),
                  };
                }""")
            assert all(filter_first.values()), filter_first
            assert page.evaluate("document.getElementById('prefs-details').open") is False
            assert page.locator("[data-testid='prefs-form']").is_visible() is False

            details[f"{width}x{height}"] = {
                "sectionOrder": order,
                "prefsOpen": False,
                "subtitle": page.locator("[data-testid='meta-line']").inner_text(),
            }
            shot(page, "A1", f"{width}x{height}")
        finally:
            context.close()
    write_json("A1", "dom-order", details)


@pytest.mark.parametrize("width,height", VIEW_PORTS, ids=lambda value: str(value))
def test_a2_a3_a4_a5_first_screen_without_scroll(browser, server, width, height):
    """A2–A5：首卡三要素在视口内、无横向滚动、窄窗不先堆偏好表单、筛选控件可操作。"""

    context, page = open_page(browser, server, f"a2-{width}x{height}", width, height)
    try:
        info = first_card_info(page)
        box = info["box"]
        assert box is not None
        assert box["y"] >= 0 and box["y"] + box["height"] <= height + 0.5, (width, height, box)

        api_item = rec(server, f"a2-{width}x{height}")["items"][0]
        assert api_item["id"] == info["gameId"]
        assert api_item["home"] in info["matchup"] and api_item["away"] in info["matchup"]
        assert "vs" in info["matchup"]
        assert info["status"] in STATUS_LABELS
        assert re.search(r"\d{2}:\d{2}", info["time"]), info["time"]
        assert re.match(r"^\d{1,3}\.\d$", info["scoreText"]), info["scoreText"]
        assert info["scoreText"] == f"{api_item['score']:.1f}"

        metrics = scroll_metrics(page)
        assert metrics["scrollY"] == 0
        assert metrics["docScrollWidth"] <= metrics["innerWidth"] + 1
        assert metrics["bodyScrollWidth"] <= metrics["innerWidth"] + 1
        shot(page, "A2", f"{width}x{height}")

        # A4：窄窗首屏不出现整张偏好表单
        form_visible = page.evaluate(
            """() => {
              const form = document.getElementById('prefs-form');
              const box = form.getBoundingClientRect();
              const open = document.getElementById('prefs-details').open;
              return { open, top: box.top, bottom: box.bottom, height: box.height,
                       viewport: window.innerHeight };
            }""")
        assert form_visible["open"] is False
        assert form_visible["top"] >= form_visible["viewport"] or form_visible["height"] <= 0

        # A5：筛选控件在首屏可见可点
        controls = {
            "date": page.locator("[data-testid='date-select']").bounding_box(),
            "includeFinished": page.locator("[data-testid='include-finished']").bounding_box(),
        }
        for key in ("all", "pref", "evening", "morning"):
            controls[key] = page.locator(f"[data-testid='window-{key}']").bounding_box()
        for name, cbox in controls.items():
            assert cbox is not None, name
            assert cbox["y"] >= 0 and cbox["y"] + cbox["height"] <= height + 0.5, (name, cbox)
            assert cbox["width"] > 0 and cbox["height"] >= 30, (name, cbox)

        # A3：展开评分明细后仍无横向滚动
        page.locator("[data-testid='breakdown-toggle']").first.click()
        page.wait_for_timeout(80)
        expanded = scroll_metrics(page)
        assert expanded["docScrollWidth"] <= expanded["innerWidth"] + 1, expanded
        assert page.locator("[data-testid='breakdown-panel']").first.is_visible()
        shot(page, "A2", f"{width}x{height}-breakdown")

        write_json("A2", f"{width}x{height}", {
            "firstCard": {"gameId": info["gameId"], "score": info["scoreText"],
                          "status": info["status"], "time": info["time"],
                          "matchup": info["matchup"], "box": box},
            "viewport": {"width": width, "height": height},
            "metricsBefore": metrics,
            "metricsAfterExpand": expanded,
            "filters": controls,
        })
    finally:
        context.close()


# --------------------------------------------------------------- 必验项 2：筛选
def test_b1_date_filter_changes_results(browser, server):
    """B1：新 viewer 直接切日期，卡片集合变化，日期控件为选中态。"""

    context, page = open_page(browser, server, "b1-date")
    try:
        before = card_ids(page)
        assert page.locator("[data-testid='date-select']").input_value() == DAYPAGE
        wait_list_change(page, lambda: page.select_option("[data-testid='date-select']", "2026-11-30"))
        after = card_ids(page)
        assert after and set(before) != set(after)
        assert page.locator("[data-testid='date-select']").input_value() == "2026-11-30"
        assert "2026-11-30" in page.locator("[data-testid='reco-meta']").inner_text()
        write_json("B1", "date-switch", {"before": before, "after": after})
        shot(page, "B1", "after-20261130")
    finally:
        context.close()


def test_b2_quick_windows_are_exclusive_and_effective(browser, server):
    """B2：四个快捷时段都可点、任一时刻仅一项选中、结果落在声明区间内。"""

    viewer = "b2-window"
    context, page = open_page(browser, server, viewer)
    try:
        declared = {
            "all": ("不限时段", None, None),
            "pref": ("不限时段", None, None),
            "evening": ("今晚 19:00–23:30", "19:00", "23:30"),
            "morning": ("明早 06:00–12:00", "06:00", "12:00"),
        }
        table = {}
        for key, (label, lower, upper) in declared.items():
            page.click(f"[data-testid='window-{key}']")
            wait_note(page, f"（{label}）")
            pressed = page.eval_on_selector_all(
                "[data-testid^='window-'][aria-pressed='true']",
                "nodes => nodes.map(n => n.dataset.window)")
            assert pressed == [key], (key, pressed)
            ids = card_ids(page)
            assert ids, key
            note = page.locator("[data-testid='filter-note']").inner_text()
            assert label.split(" ")[0] in note or label in note, (key, note)

            items = {item["id"]: item for item in rec(server, viewer, window=key)["items"]}
            for game_id in ids:
                tipoff = items[game_id]["tipoffLabel"]
                if lower:
                    assert lower <= tipoff <= upper, (key, game_id, tipoff)
            table[key] = {"label": label, "ids": ids, "pressed": pressed, "note": note,
                          "shown": page.locator("[data-testid='reco-card']").count()}
            shot(page, "B2", key)

        assert len({tuple(values["ids"]) for values in table.values()}) >= 2
        assert set(table["evening"]["ids"]) != set(table["all"]["ids"])
        write_json("B2", "windows", table)
    finally:
        context.close()


def test_b3_include_finished_toggle(browser, server):
    """B3：关闭「含已结束」后无已结束卡；开启后已结束场次出现/匹配数增加。"""

    viewer = "b3-finished"
    server.save_preferences(viewer, topN=20)
    context, page = open_page(browser, server, viewer)
    try:
        statuses_on = page.eval_on_selector_all(
            "[data-testid='reco-card'] [data-testid='card-status']", "nodes => nodes.map(n => n.textContent)")
        assert "已结束" in statuses_on

        page.click("[data-testid='include-finished']")
        wait_note(page, "不含已结束")
        assert page.get_attribute("[data-testid='include-finished']", "aria-pressed") == "false"
        statuses_off = page.eval_on_selector_all(
            "[data-testid='reco-card'] [data-testid='card-status']", "nodes => nodes.map(n => n.textContent)")
        assert statuses_off and "已结束" not in statuses_off
        assert rec(server, viewer, include_finished=False)["meta"]["matching"] == \
            rec(server, viewer)["meta"]["matching"] - 1
        shot(page, "B3", "20261129-off")

        page.click("[data-testid='include-finished']")
        wait_note(page, "含已结束")
        assert "已结束" in page.eval_on_selector_all(
            "[data-testid='reco-card'] [data-testid='card-status']", "nodes => nodes.map(n => n.textContent)")
        write_json("B3", "statuses", {"on": statuses_on, "off": statuses_off})
    finally:
        context.close()


def test_b4_empty_state_message(browser, server):
    """B4：0 匹配组合给出明确空结果文案，不残留上一次结果。"""

    viewer = "b4-empty"
    context, page = open_page(browser, server, viewer)
    try:
        wait_list_change(page, lambda: page.select_option("[data-testid='date-select']", "2026-11-28"))
        wait_list_change(page, lambda: page.click("[data-testid='include-finished']"))
        empty = page.locator("[data-testid='reco-empty']")
        expect(empty).to_be_visible()
        assert "没有匹配的比赛" in empty.inner_text()
        assert "0 场" in empty.inner_text()
        assert page.locator("[data-testid='reco-card']").count() == 0
        meta = rec(server, viewer, date="2026-11-28", include_finished=False)["meta"]
        assert meta["matching"] == 0
        shot(page, "B4", "20261128-no-final")
        write_json("B4", "empty", {"matching": meta["matching"],
                                   "text": empty.inner_text()})
    finally:
        context.close()


def test_b5_filters_do_not_write_preferences(browser, server):
    """B5：连续切换筛选后偏好 JSON 深度相等，刷新后摘要不变。"""

    viewer = "b5-isolation"
    status, _ = server.save_preferences(viewer, homeTeam="北城飞鸟", starPlayer="林北",
                                        competition="常规赛", timeWindow="19:00-23:30", topN=4)
    assert status == 200
    before = prefs_of(server, viewer)

    context, page = open_page(browser, server, viewer)
    try:
        summary_before = page.locator("[data-testid='pref-summary-line']").inner_text()
        for window, label in (("evening", "今晚 19:00–23:30"), ("morning", "明早 06:00–12:00"),
                              ("all", "不限时段"), ("pref", "19:00–23:30")):
            page.click(f"[data-testid='window-{window}']")
            wait_note(page, f"（{label}）")
        page.click("[data-testid='include-finished']")
        wait_note(page, "不含已结束")
        page.select_option("[data-testid='date-select']", "2026-11-30")
        wait_note(page, "2026-11-30")
        assert prefs_of(server, viewer) == before

        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready='1']")
        assert page.locator("[data-testid='pref-summary-line']").inner_text() == summary_before
        assert prefs_of(server, viewer) == before
        write_json("B5", "preferences", {"before": before, "after": prefs_of(server, viewer),
                                         "summary": summary_before})
        shot(page, "B5", "after-filters")
    finally:
        context.close()


def test_b6_b7_preferences_save_reload_and_topn(browser, server):
    """B6/B7：偏好保存刷新回显；TopN 边界与非法输入保留原值。"""

    viewer = "b6-prefs"
    context, page = open_page(browser, server, viewer)
    try:
        page.locator("[data-testid='prefs-summary']").click()
        expect(page.locator("[data-testid='prefs-form']")).to_be_visible()

        page.select_option("[data-testid='pref-home']", "北城飞鸟")
        page.select_option("[data-testid='pref-star']", "林北")
        page.fill("[data-testid='pref-topn']", "1")
        wait_list_change(page, lambda: page.click("[data-testid='pref-save']"))
        assert page.locator("[data-testid='reco-card']").count() == 1
        expect(page.locator("[data-testid='pref-summary-line']")).to_contain_text("北城飞鸟")
        shot(page, "B6", "topn-1")

        page.fill("[data-testid='pref-topn']", "20")
        wait_list_change(page, lambda: page.click("[data-testid='pref-save']"))
        matching = rec(server, viewer)["meta"]["matching"]
        assert page.locator("[data-testid='reco-card']").count() == min(20, matching)

        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready='1']")
        assert page.locator("[data-testid='pref-topn']").input_value() == "20"
        expect(page.locator("[data-testid='pref-summary-line']")).to_contain_text("林北")
        assert prefs_of(server, viewer)["topN"] == 20

        page.locator("[data-testid='prefs-summary']").click()
        for raw in ("0", "21", "abc"):
            page.fill("[data-testid='pref-topn']", raw)
            page.click("[data-testid='pref-save']")
            error = page.locator("[data-testid='pref-error']")
            expect(error).to_be_visible()
            expect(error).to_contain_text("1–20")
            assert page.locator("[data-testid='pref-topn']").input_value() == "20"
            assert prefs_of(server, viewer)["topN"] == 20
        shot(page, "B7", "invalid-topn")
        write_json("B7", "topn", {"matching": matching, "saved": prefs_of(server, viewer)})
    finally:
        context.close()


# --------------------------------------------------------------- 必验项 3：评分明细
def test_c1_c2_c3_c4_c6_breakdown_matches_algorithm(browser, server):
    """C1/C2/C3/C4/C6：卡面分、展开收起、分项全集、合计一致、常量可追溯。"""

    viewer = "c1-breakdown"
    server.save_preferences(viewer, topN=20)
    context, page = open_page(browser, server, viewer)
    try:
        card = page.locator("[data-testid='reco-card']").first
        game_id = card.get_attribute("data-game-id")
        api_item = next(item for item in rec(server, viewer)["items"] if item["id"] == game_id)

        # C1
        score_text = card.locator("[data-testid='card-score']").inner_text()
        assert re.match(r"^\d{1,3}\.\d$", score_text)
        assert float(score_text) == api_item["score"]
        shot(page, "C1", "card-score")

        # C2：默认收起 → 展开 → 收起
        toggle = card.locator("[data-testid='breakdown-toggle']")
        panel = card.locator("[data-testid='breakdown-panel']")
        assert toggle.get_attribute("aria-expanded") == "false"
        assert panel.is_visible() is False
        toggle.click()
        assert toggle.get_attribute("aria-expanded") == "true"
        expect(panel).to_be_visible()
        shot(page, "C2", "expanded")
        toggle.click()
        assert toggle.get_attribute("aria-expanded") == "false"
        assert panel.is_visible() is False

        # C3/C4：分项集合 = factors + 热门项；行和与合计一致
        toggle.click()
        rows = card.locator("[data-testid='breakdown-panel'] .bd-row").evaluate_all(
            """nodes => nodes.map(n => ({
                key: n.dataset.factor, kind: n.dataset.kind,
                label: n.querySelector('.bd-label').textContent,
                delta: n.querySelector('.bd-delta').textContent,
                text: n.querySelector('.bd-text').textContent }))""")
        keys = [row["key"] for row in rows]
        assert keys == [factor["factor"] for factor in api_item["factors"]] + ["popularity"]
        labels = {row["key"]: row["label"] for row in rows}
        assert labels["strong_matchup"] == "强强对话" or "strong_matchup" not in labels
        assert labels["popularity"] == "热门关注"
        for row in rows:
            assert row["text"].strip(), row
        total_text = card.locator("[data-testid='breakdown-total']").inner_text()
        assert float(total_text) == api_item["score"]
        row_sum = round(sum(float(row["delta"].replace("+", "")) for row in rows), 2)
        assert abs(row_sum - api_item["score"]) <= 0.1 + 1e-9, (row_sum, api_item["score"])

        recomputed = round(sum(factor["delta"] for factor in api_item["factors"])
                           + api_item["popularity"] * 0.15, 1)
        assert recomputed == api_item["score"]

        # C6：明细中的分项常量与代码常量一致
        code = (ROOT / "nba" / "recommend.py").read_text(encoding="utf-8")
        for constant in ('"strong_matchup": 18.0', '"close_record": 12.0', '"star_playing": 10.0',
                         '"win_streak": 8.0', '"favorite_team": 15.0', '"favorite_star": 10.0',
                         '"competition_match": 6.0', "POPULARITY_FACTOR = 0.15",
                         '"not_interested": -60.0', '"watched": -25.0'):
            assert constant in code, constant
        write_json("C3", "breakdown", {"gameId": game_id, "score": api_item["score"],
                                       "rows": rows, "totalText": total_text,
                                       "factors": api_item["factors"]})
        shot(page, "C3", "rows")
    finally:
        context.close()


def test_c5_feedback_negative_row_and_score_shift(browser, server):
    """C5：不感兴趣 −60.0、已观看 −25.0、取消标记后回落。"""

    viewer = "c5-feedback"
    server.save_preferences(viewer, topN=20)
    context, page = open_page(browser, server, viewer)
    try:
        first = page.locator("[data-testid='reco-card']").first
        game_id = first.get_attribute("data-game-id")
        base_score = float(first.get_attribute("data-score"))

        def card():
            return page.locator(f"[data-testid='reco-card'][data-game-id='{game_id}']")

        def expand():
            toggle = card().locator("[data-testid='breakdown-toggle']")
            if toggle.get_attribute("aria-expanded") == "false":
                toggle.click()

        def feedback_rows():
            expand()
            return page.eval_on_selector_all(
                f"[data-game-id='{game_id}'] [data-testid='breakdown-panel'] .bd-row",
                "nodes => nodes.map(n => ({key: n.dataset.factor, "
                "delta: n.querySelector('.bd-delta').textContent, "
                "label: n.querySelector('.bd-label').textContent}))")

        table = {"gameId": game_id, "base": base_score}
        # 标记不感兴趣：−60.0
        wait_list_change(page, lambda: card().locator("button[data-action='not_interested']").click())
        score_marked = float(card().get_attribute("data-score"))
        rows = feedback_rows()
        penalty = next(row for row in rows if row["key"] == "feedback")
        assert penalty["delta"].strip() == "-60.0", penalty
        assert "扣分" in penalty["label"]
        assert round(base_score - score_marked, 1) == 60.0
        table.update({"notInterested": score_marked, "notInterestedRow": penalty})
        shot(page, "C5", "not-interested")

        # 改为已观看：−25.0
        wait_list_change(page, lambda: card().locator("button[data-action='watched']").click())
        score_watched = float(card().get_attribute("data-score"))
        rows = feedback_rows()
        penalty = next(row for row in rows if row["key"] == "feedback")
        assert penalty["delta"].strip() == "-25.0", penalty
        assert round(base_score - score_watched, 1) == 25.0
        table.update({"watched": score_watched, "watchedRow": penalty})
        shot(page, "C5", "watched")

        # 取消标记：负贡献消失，分数恢复
        wait_list_change(page, lambda: card().locator("button[data-action='clear']").click())
        score_cleared = float(card().get_attribute("data-score"))
        rows = feedback_rows()
        assert not any(row["key"] == "feedback" for row in rows)
        assert score_cleared == base_score
        table["cleared"] = score_cleared
        shot(page, "C5", "cleared")
        write_json("C5", "scores", table)
    finally:
        context.close()


# --------------------------------------------------------------- 回归抽检
def test_r1_r2_feedback_and_live_advice_regressions(browser, server):
    """R1/R2：反馈标记仍生效；实时建议同场景重复请求签名一致。"""

    viewer = "r1-regression"
    server.save_preferences(viewer, topN=20)
    context, page = open_page(browser, server, viewer)
    try:
        first = page.locator("[data-testid='reco-card']").first
        game_id = first.get_attribute("data-game-id")
        wait_list_change(page, lambda: first.locator("button[data-action='not_interested']").click())
        expect(page.locator("[data-testid='feedback-strip']")).to_be_visible()
        expect(page.locator(f"[data-feedback-item='{game_id}']")).to_contain_text("已标记不感兴趣")
        expect(page.locator(f"[data-game-id='{game_id}'] [data-testid='feedback-badge']")).to_be_visible()
        shot(page, "R1", "feedback")

        page.select_option("[data-testid='scene-select']", "clutch-q4-tie")
        expect(page.locator("[data-testid='live-body']")).to_contain_text("04:30")
        first_text = page.locator("[data-testid='live-body']").inner_text()
        signature = re.search(r"建议签名 ([0-9a-f]+)", first_text).group(1)
        page.select_option("[data-testid='scene-select']", "blowout-q3")
        expect(page.locator("[data-testid='live-body']")).to_contain_text("88-64")
        page.select_option("[data-testid='scene-select']", "clutch-q4-tie")
        expect(page.locator("[data-testid='live-body']")).to_contain_text("04:30")
        again = page.locator("[data-testid='live-body']").inner_text()
        assert re.search(r"建议签名 ([0-9a-f]+)", again).group(1) == signature
        shot(page, "R2", "live-advice")
        write_json("R2", "signature", {"signature": signature})
    finally:
        context.close()
