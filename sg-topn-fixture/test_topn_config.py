"""首页推荐场次 TopN 配置的接口测试（合成数据，可重复运行）。

运行：cd sg-topn-fixture && python3 -m unittest -v test_topn_config
每个用例都使用独立的临时 SQLite 库和独立端口，重复执行互不影响。
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
GAMES = json.loads((ROOT / "games.json").read_text(encoding="utf-8"))
# 验收契约（Issue #13 及后续评论）：默认 7 条，可保存 1-20。
DEFAULT_TOP_N = 7
MIN_TOP_N = 1
MAX_TOP_N = 20
MATCHED = len(GAMES)


class Fixture:
    """以独立进程运行 server.py，模拟真实重启。"""

    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.process = None
        self.base_url = None

    def start(self):
        env = dict(os.environ, NBA_FIXTURE_DB=str(self.db_path), PYTHONUNBUFFERED="1")
        self.process = subprocess.Popen(
            [sys.executable, str(ROOT / "server.py"), "--port", "0"],
            cwd=str(ROOT), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        line = self.process.stdout.readline().strip()
        if not re.fullmatch(r"http://127\.0\.0\.1:\d+", line):
            self.stop()
            raise RuntimeError("fixture server did not start: %r" % line)
        self.base_url = line
        return self

    def stop(self):
        process, self.process = self.process, None
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()

    def call(self, path, method="GET", payload=None):
        headers = {}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        request = Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=10) as response:
                status, raw, content_type = response.status, response.read(), response.headers.get("Content-Type", "")
        except HTTPError as error:
            status, raw, content_type = error.code, error.read(), error.headers.get("Content-Type", "")
        if content_type.startswith("application/json"):
            return status, json.loads(raw)
        return status, raw.decode()


class TopNConfigTest(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tempdir.name) / "fixture.sqlite"
        self.fixture = Fixture(self.db_path).start()

    def tearDown(self):
        self.fixture.stop()
        self.tempdir.cleanup()

    # -- 便捷断言 ---------------------------------------------------------
    def save(self, payload, viewer="A"):
        return self.fixture.call("/api/preferences?viewer=%s" % viewer, "PUT", payload)

    def saved_top_n(self, viewer="A"):
        status, body = self.fixture.call("/api/preferences?viewer=%s" % viewer)
        self.assertEqual(status, 200, body)
        return body["topN"]

    def recommendations(self, viewer="A", limit=None):
        path = "/api/recommendations?viewer=%s" % viewer
        if limit is not None:
            path += "&limit=%s" % limit
        status, body = self.fixture.call(path)
        self.assertEqual(status, 200, body)
        return body

    # -- 默认值 -----------------------------------------------------------
    def test_defaults_to_five_for_every_viewer(self):
        for viewer in ("A", "B", "C"):
            self.assertEqual(self.saved_top_n(viewer), DEFAULT_TOP_N)
            body = self.recommendations(viewer)
            self.assertEqual(body["topN"], DEFAULT_TOP_N)
            self.assertEqual(len(body["items"]), DEFAULT_TOP_N)
            self.assertEqual(body["limitSource"], "preference")

    def test_homepage_exposes_topn_control(self):
        status, html = self.fixture.call("/?viewer=A")
        self.assertEqual(status, 200)
        self.assertIn('id="topn"', html)
        self.assertIn('type="number"', html)
        self.assertIn('min="%d"' % MIN_TOP_N, html)
        self.assertIn('max="%d"' % MAX_TOP_N, html)
        self.assertIn("/api/preferences", html)

    # -- 可保存 1-20 ------------------------------------------------------
    def test_saved_value_drives_homepage_list(self):
        for value in (1, 3, 7, MAX_TOP_N):
            status, body = self.save({"league": "NBA", "topN": value})
            self.assertEqual(status, 200, body)
            self.assertEqual(body["topN"], value)
            self.assertEqual(self.saved_top_n(), value)
            items = self.recommendations()["items"]
            self.assertEqual(len(items), min(value, MATCHED))

    def test_boundaries_one_and_twenty_accepted(self):
        for value in (MIN_TOP_N, MAX_TOP_N):
            status, body = self.save({"topN": value})
            self.assertEqual(status, 200, body)
            self.assertEqual(self.saved_top_n(), value)

    # -- A/B/C 身份分开 ---------------------------------------------------
    def test_viewers_are_isolated(self):
        self.assertEqual(self.save({"topN": 2}, "A")[0], 200)
        self.assertEqual(self.save({"topN": 8}, "B")[0], 200)
        self.assertEqual(self.save({"topN": 20}, "C")[0], 200)
        self.assertEqual(self.saved_top_n("A"), 2)
        self.assertEqual(self.saved_top_n("B"), 8)
        self.assertEqual(self.saved_top_n("C"), 20)
        self.assertEqual(len(self.recommendations("A")["items"]), 2)
        self.assertEqual(len(self.recommendations("B")["items"]), 8)
        self.assertEqual(len(self.recommendations("C")["items"]), MATCHED)

    # -- 重启生效 ---------------------------------------------------------
    def test_preferences_survive_restart(self):
        self.assertEqual(self.save({"topN": 7}, "A")[0], 200)
        self.assertEqual(self.save({"topN": 2}, "B")[0], 200)
        self.fixture.stop()
        self.fixture = Fixture(self.db_path).start()
        self.assertEqual(self.saved_top_n("A"), 7)
        self.assertEqual(self.saved_top_n("B"), 2)
        self.assertEqual(self.saved_top_n("C"), DEFAULT_TOP_N)
        self.assertEqual(len(self.recommendations("A")["items"]), 7)
        self.assertEqual(len(self.recommendations("B")["items"]), 2)

    # -- 显式 limit 优先 --------------------------------------------------
    def test_explicit_limit_wins_over_saved_value(self):
        self.assertEqual(self.save({"topN": 2})[0], 200)
        body = self.recommendations(limit=6)
        self.assertEqual(body["limitSource"], "explicit")
        self.assertEqual(len(body["items"]), 6)
        self.assertEqual(body["topN"], 2)
        self.assertEqual(len(self.recommendations(limit=1)["items"]), 1)
        self.assertEqual(len(self.recommendations()["items"]), 2)
        # 显式 limit 不影响已保存值。
        self.assertEqual(self.saved_top_n(), 2)

    def test_explicit_limit_capped_by_matched_games(self):
        self.assertEqual(self.save({"topN": 3})[0], 200)
        body = self.recommendations(limit=999)
        self.assertEqual(body["applied"], MATCHED)
        self.assertEqual(len(body["items"]), MATCHED)

    def test_explicit_limit_zero_rejected(self):
        self.assertEqual(self.save({"topN": 4})[0], 200)
        status, body = self.fixture.call("/api/recommendations?viewer=A&limit=0")
        self.assertEqual(status, 400, body)
        self.assertIn("error", body)
        self.assertEqual(self.saved_top_n(), 4)
        self.assertEqual(len(self.recommendations()["items"]), 4)

    # -- 榜单上限为匹配比赛数 ---------------------------------------------
    def test_list_never_exceeds_matched_games(self):
        self.assertEqual(self.save({"topN": MAX_TOP_N})[0], 200)
        body = self.recommendations()
        self.assertEqual(body["available"], MATCHED)
        self.assertEqual(body["applied"], MATCHED)
        self.assertEqual(len(body["items"]), MATCHED)
        self.assertEqual([item["id"] for item in body["items"]], [game["id"] for game in GAMES])

    # -- 非法值返回参数错误且原值有效 -------------------------------------
    def test_invalid_values_rejected_and_previous_value_kept(self):
        self.assertEqual(self.save({"league": "NBA", "topN": 6})[0], 200)
        invalid_payloads = (
            {"topN": 0},
            {"topN": MAX_TOP_N + 1},
            {"topN": -3},
            {"topN": 5.5},
            {"topN": "abc"},
            {"topN": True},
            {"topN": None},
            {"league": "NBA", "topN": 0},
            {"league": "NBA", "topN": MAX_TOP_N + 1},
        )
        for payload in invalid_payloads:
            status, body = self.save(payload)
            self.assertEqual(status, 400, (payload, body))
            self.assertIn("error", body)
            self.assertEqual(self.saved_top_n(), 6, payload)
            self.assertEqual(len(self.recommendations()["items"]), 6)
        # 非法请求也没有改动 league，原记录整体保活。
        status, prefs = self.fixture.call("/api/preferences?viewer=A")
        self.assertEqual(status, 200)
        self.assertEqual(prefs, {"league": "NBA", "topN": 6})

    # -- 写入可重复 -------------------------------------------------------
    def test_repeated_writes_are_stable(self):
        for _ in range(3):
            status, body = self.save({"league": "NBA", "topN": 9})
            self.assertEqual(status, 200, body)
            self.assertEqual(body, {"league": "NBA", "topN": 9})
            self.assertEqual(self.saved_top_n(), 9)
            self.assertEqual(len(self.recommendations()["items"]), min(9, MATCHED))

    def test_league_only_update_keeps_topn(self):
        self.assertEqual(self.save({"topN": 9})[0], 200)
        status, body = self.save({"league": "NBA"})
        self.assertEqual(status, 200, body)
        self.assertEqual(body, {"league": "NBA", "topN": 9})
        status, body = self.save({"league": "CBA"})
        self.assertEqual(status, 400, body)
        self.assertEqual(self.saved_top_n(), 9)

    def test_unknown_fields_are_ignored_and_empty_body_rejected(self):
        self.assertEqual(self.save({"topN": 4})[0], 200)
        status, body = self.save({"topN": 4, "note": "synthetic"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.saved_top_n(), 4)
        status, body = self.save({})
        self.assertEqual(status, 400, body)

    def test_old_database_is_upgraded_in_place(self):
        # 基线版本只有 (viewer, league) 两列，新版要在同一库上继续读。
        self.fixture.stop()
        import sqlite3

        with sqlite3.connect(self.db_path) as db:
            db.execute("CREATE TABLE preferences (viewer TEXT PRIMARY KEY, league TEXT NOT NULL)")
            db.execute("INSERT INTO preferences VALUES ('A', 'NBA')")
        self.fixture = Fixture(self.db_path).start()
        status, prefs = self.fixture.call("/api/preferences?viewer=A")
        self.assertEqual(status, 200, prefs)
        self.assertEqual(prefs, {"league": "NBA", "topN": DEFAULT_TOP_N})
        status, body = self.save({"topN": 7})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.saved_top_n(), 7)

    def test_saved_values_are_kept_when_default_changes(self):
        # 模拟上一版（默认 5）留下的库：A 显式保存 5，B 显式保存 3，C 从未保存。
        self.fixture.stop()
        import sqlite3

        with sqlite3.connect(self.db_path) as db:
            db.execute(
                "CREATE TABLE preferences (viewer TEXT PRIMARY KEY, league TEXT NOT NULL, "
                "top_n INTEGER NOT NULL DEFAULT 5)"
            )
            db.executemany("INSERT INTO preferences VALUES (?, 'NBA', ?)", [("A", 5), ("B", 3)])
        self.fixture = Fixture(self.db_path).start()

        self.assertEqual(self.saved_top_n("A"), 5)
        self.assertEqual(self.saved_top_n("B"), 3)
        self.assertEqual(self.saved_top_n("C"), DEFAULT_TOP_N)
        self.assertEqual(len(self.recommendations("A")["items"]), 5)
        self.assertEqual(len(self.recommendations("B")["items"]), 3)
        self.assertEqual(len(self.recommendations("C")["items"]), DEFAULT_TOP_N)
        # 显式 limit 仍然优先于保存值和新的默认值。
        self.assertEqual(len(self.recommendations("A", limit=6)["items"]), 6)
        # 显式保存 5 之后不会被新默认值改回 7。
        self.assertEqual(self.save({"topN": 5}, "C")[0], 200)
        self.assertEqual(self.saved_top_n("C"), 5)
        self.fixture.stop()
        self.fixture = Fixture(self.db_path).start()
        self.assertEqual(self.saved_top_n("C"), 5)

    def test_addresses_are_validated(self):
        status, body = self.fixture.call("/api/preferences?viewer=D")
        self.assertEqual(status, 400, body)
        status, body = self.fixture.call("/api/recommendations?viewer=D")
        self.assertEqual(status, 400, body)


if __name__ == "__main__":
    unittest.main()