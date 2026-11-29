"""浏览器端自测（Playwright）：首页可操作、桌面 1440 / 窄屏 390 布局、保存刷新、非法输入、反馈重算。

运行前需要安装 playwright（pip install playwright && playwright install chromium）。
缺少浏览器时该文件自动跳过，不影响其余自测。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

sync_api = pytest.importorskip("playwright.sync_api", reason="未安装 playwright，跳过浏览器自测")
from playwright.sync_api import expect  # noqa: E402

EVIDENCE = Path(__file__).resolve().parent.parent / "evidence"
DESKTOP = {"width": 1440, "height": 900}
NARROW = {"width": 390, "height": 844}


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as playwright:
        instance = playwright.chromium.launch(args=["--disable-dev-shm-usage", "--no-sandbox"])
        try:
            yield instance
        finally:
            instance.close()


@pytest.fixture()
def page_and_server(server, browser):
    context = browser.new_context(viewport=DESKTOP, locale="zh-CN")
    page = context.new_page()
    page.set_default_timeout(15000)
    page.goto(server.url("/?viewer=ui-check"), wait_until="domcontentloaded")
    page.wait_for_selector("body[data-ready='1']")
    try:
        yield page, server
    finally:
        context.close()


def open_prefs(page) -> None:
    """第 2 轮首页把偏好面板收进折叠区，测试先展开再操作表单。"""

    details = page.locator("[data-testid='prefs-details']")
    if details.get_attribute("open") is None:
        page.locator("[data-testid='prefs-summary']").click()
    expect(page.locator("[data-testid='prefs-form']")).to_be_visible()


def no_horizontal_scroll(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")


def test_home_page_renders_five_recommendations(page_and_server):
    page, _ = page_and_server
    assert "NBA 观赛助手" in page.title()
    cards = page.locator("[data-testid='reco-card']")
    assert cards.count() == 5, "默认 TopN=5 应渲染 5 张推荐卡"
    scores = [float(cards.nth(i).get_attribute("data-score")) for i in range(cards.count())]
    assert scores == sorted(scores, reverse=True)
    assert page.locator("[data-testid='pref-topn']").input_value() == "5"
    # 五要素：对阵、状态、时间、理由、分数
    first = cards.first.inner_text()
    for token in ("未开始" if "未开始" in first else "进行中", "开赛", "预计结束", "推荐理由", "综合分"):
        assert token in first, f"缺少卡片要素：{token}"
    assert page.locator("[data-testid='live-action']").inner_text() in {"建议切换", "择机切换", "建议继续观看"}


def test_desktop_layout_has_no_overflow(page_and_server):
    page, _ = page_and_server
    page.set_viewport_size(DESKTOP)
    page.wait_for_timeout(200)
    assert no_horizontal_scroll(page)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(EVIDENCE / "desktop-1440.png"), full_page=True)


def test_narrow_layout_is_usable(page_and_server):
    page, _ = page_and_server
    page.set_viewport_size(NARROW)
    page.wait_for_timeout(200)
    assert no_horizontal_scroll(page), "390 宽不应出现横向滚动"
    cards = page.locator("[data-testid='reco-card']")
    assert cards.count() == 5
    for index in range(cards.count()):
        box = cards.nth(index).bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= NARROW["width"] + 1
    open_prefs(page)
    save_button = page.locator("[data-testid='pref-save']")
    save_button.scroll_into_view_if_needed()
    box = save_button.bounding_box()
    assert box and box["height"] >= 40, "窄屏下按钮触控高度应不少于 40px"
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(EVIDENCE / "mobile-390.png"), full_page=True)


def test_save_preferences_and_reload(page_and_server):
    page, _ = page_and_server
    open_prefs(page)
    page.select_option("[data-testid='pref-home']", "北城飞鸟")
    page.select_option("[data-testid='pref-star']", "林北")
    page.select_option("[data-testid='pref-window']", "19:00-23:30")
    page.fill("[data-testid='pref-topn']", "7")
    page.click("[data-testid='pref-save']")
    expect(page.locator("[data-testid='pref-saved']")).to_contain_text("北城飞鸟")
    expect(page.locator("[data-testid='pref-saved']")).to_contain_text("条数 7")
    page.screenshot(path=str(EVIDENCE / "pref-saved.png"), full_page=True)

    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("body[data-ready='1']")
    open_prefs(page)
    assert page.locator("[data-testid='pref-topn']").input_value() == "7"
    expect(page.locator("[data-testid='pref-saved']")).to_contain_text("北城飞鸟")
    expect(page.locator("[data-testid='pref-saved']")).to_contain_text("19:00–23:30")
    assert page.locator("[data-testid='reco-card']").count() <= 7


@pytest.mark.parametrize("raw", ["0", "21", "-1", "", "abc", "5.5"])
def test_invalid_topn_shows_hint_and_keeps_value(page_and_server, raw):
    page, _ = page_and_server
    open_prefs(page)
    page.fill("[data-testid='pref-topn']", "5")
    page.click("[data-testid='pref-save']")
    expect(page.locator("[data-testid='toast']")).to_contain_text("偏好已保存")

    page.fill("[data-testid='pref-topn']", raw)
    page.click("[data-testid='pref-save']")
    error = page.locator("[data-testid='pref-error']")
    expect(error).to_be_visible()
    expect(error).to_contain_text("1–20")
    assert page.locator("[data-testid='pref-topn']").input_value() == "5", "非法输入必须保留原值 5"
    expect(page.locator("[data-testid='toast']")).to_contain_text("已保留原值")
    assert page.locator("[data-testid='reco-card']").count() == 5
    # 先截图（错误提示与吐司可见），再做刷新验证
    page.screenshot(path=str(EVIDENCE / "pref-invalid.png"), full_page=True)

    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("body[data-ready='1']")
    open_prefs(page)
    assert page.locator("[data-testid='pref-topn']").input_value() == "5"
    expect(page.locator("[data-testid='pref-error']")).to_be_hidden()


def test_feedback_recomputes_immediately(page_and_server):
    page, _ = page_and_server
    first_id = page.locator("[data-testid='reco-card']").first.get_attribute("data-game-id")
    page.locator("[data-testid='reco-card']").first.locator("button[data-action='not_interested']").click()
    strip = page.locator("[data-testid='feedback-strip']")
    expect(strip).to_be_visible()
    expect(page.locator(f"[data-feedback-item='{first_id}']")).to_contain_text("已标记不感兴趣")

    second_card = page.locator("[data-testid='reco-card']").first
    second_card.locator("button[data-action='watched']").click()
    expect(page.locator("[data-testid='feedback-strip']")).to_contain_text("已标记已观看")
    page.screenshot(path=str(EVIDENCE / "feedback.png"), full_page=True)

    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("body[data-ready='1']")
    expect(page.locator("[data-testid='feedback-strip']")).to_be_visible()
    expect(page.locator(f"[data-feedback-item='{first_id}']")).to_contain_text("已标记不感兴趣")


def test_live_switch_advice(page_and_server):
    page, _ = page_and_server
    live = page.locator("[data-testid='live-body']")
    page.select_option("[data-testid='scene-select']", "clutch-q4-tie")
    expect(live).to_contain_text("04:30")          # 等异步渲染完成，避免读到上一个场景
    expect(page.locator("[data-testid='live-action']")).to_have_text("建议切换")
    body = live.inner_text()
    assert "分差 0 分" in body
    page.locator("[data-testid='live-body']").screenshot(path=str(EVIDENCE / "live-advice.png"))

    page.select_option("[data-testid='scene-select']", "blowout-q3")
    expect(live).to_contain_text("88-64")
    expect(page.locator("[data-testid='live-action']")).to_have_text("建议继续观看")
    page.locator("[data-testid='live-body']").screenshot(path=str(EVIDENCE / "live-advice-stay.png"))


def test_date_switch_recomputes(page_and_server):
    page, _ = page_and_server
    page.select_option("[data-testid='date-select']", "2026-12-02")
    page.wait_for_function("document.querySelector('[data-testid=reco-meta]').textContent.includes('2026-12-02')")
    expect(page.locator("[data-testid='reco-note']")).to_contain_text("按实际匹配显示")
    assert page.locator("[data-testid='reco-card']").count() == 3