"""首页推荐场次 TopN 配置的自测（只用合成数据，可重复运行）。

运行：cd sg-topn-fixture && python3 -m unittest -v test_topn_config
每个用例使用独立临时 SQLite 库和独立端口；重启用例真正停止并重新拉起 server.py 进程。
"""

import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
GAMES = json.loads((ROOT / "games.json").read_text(encoding="utf-8"))
AVAILABLE = len(GAMES)
DEFAULT_TOP_N = 5
VIEWERS = ("A", "B", "C")


class Fixture:
    """以独立子进程运行 server.py；stop/start 即真实重启。"""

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
            if stream:
                stream.close()

    def restart(self):
        self.stop()
        return self.start()

    def request(self, path, method="GET", body=None):
        data = None if body is None else json.dumps(body).encode()
        request = Request(self.base_url + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urlopen(request, timeout=5) as response:
                status, raw, content_type = response.status, response.read().decode(), response.headers.get("Content-Type", "")
        except HTTPError as error:
            status, raw, content_type = error.code, error.read().decode(), error.headers.get("Content-Type", "")
        if "application/json" in content_type and raw:
            return status, json.loads(raw)
        return status, raw or None

    def preferences(self, viewer):
        status, body = self.request("/api/preferences?" + urlencode({"viewer": viewer}))
        if status != 200:
            raise AssertionError("preferences failed: %s %s" % (status, body))
        return body

    def save(self, viewer, value):
        return self.request("/api/preferences?" + urlencode({"viewer": viewer}), "PUT", {"topN": value})

    def recommendations(self, viewer, limit=None):
        query = {"viewer": viewer}
        if limit is not None:
            query["limit"] = limit
        return self.request("/api/recommendations?" + urlencode(query))


class TopNConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fixture = Fixture(Path(self.tmp.name) / "prefs.sqlite").start()

    def tearDown(self):
        self.fixture.stop()
        self.tmp.cleanup()

    def list_len(self, viewer, limit=None):
        status, body = self.fixture.recommendations(viewer, limit)
        self.assertEqual(200, status, body)
        return len(body["items"])

    # AC-1 默认 5 条
    def test_default_is_five_before_any_save(self):
        self.assertEqual(5, DEFAULT_TOP_N)
        for viewer in VIEWERS:
            self.assertEqual(5, self.fixture.preferences(viewer)["topN"])
            status, body = self.fixture.recommendations(viewer)
            self.assertEqual(200, status, body)
            self.assertEqual([game["id"] for game in GAMES[:5]], [game["id"] for game in body["items"]])
            self.assertEqual("preference", body["limitSource"])

    # AC-2 可保存 1-20 全量遍历
    def test_can_save_every_value_from_one_to_twenty(self):
        for value in range(1, 21):
            status, body = self.fixture.save("A", value)
            self.assertEqual(200, status, body)
            self.assertEqual(value, body["topN"])
            self.assertEqual(value, self.fixture.preferences("A")["topN"])

    # AC-3 列表长度不超过匹配比赛数
    def test_list_length_is_capped_by_available_games(self):
        self.assertEqual(8, AVAILABLE)
        for value, expected in ((1, 1), (5, 5), (8, 8), (9, 8), (20, 8)):
            status, _ = self.fixture.save("A", value)
            self.assertEqual(200, status)
            self.assertEqual(expected, self.list_len("A"), "topN=%d" % value)

    # AC-4 A/B/C 分别保存
    def test_viewers_are_isolated(self):
        for viewer, value in (("A", 3), ("B", 7), ("C", 12)):
            status, _ = self.fixture.save(viewer, value)
            self.assertEqual(200, status)
        for viewer, value, expected_len in (("A", 3, 3), ("B", 7, 7), ("C", 12, 8)):
            self.assertEqual(value, self.fixture.preferences(viewer)["topN"])
            self.assertEqual(expected_len, self.list_len(viewer))
        # 再次写 B 不影响 A/C
        self.fixture.save("B", 4)
        self.assertEqual(3, self.fixture.preferences("A")["topN"])
        self.assertEqual(12, self.fixture.preferences("C")["topN"])

    # AC-5 重启后继续生效
    def test_values_survive_restart(self):
        for viewer, value in (("A", 3), ("B", 7), ("C", 12)):
            self.fixture.save(viewer, value)
        self.fixture.restart()
        for viewer, value, expected_len in (("A", 3, 3), ("B", 7, 7), ("C", 12, 8)):
            self.assertEqual(value, self.fixture.preferences(viewer)["topN"])
            self.assertEqual(expected_len, self.list_len(viewer))

    # AC-6 基线库跨版本读取
    def test_baseline_database_is_upgraded_in_place(self):
        self.fixture.stop()
        db_path = self.fixture.db_path
        with sqlite3.connect(db_path) as db:
            db.execute("CREATE TABLE preferences (viewer TEXT PRIMARY KEY, league TEXT NOT NULL)")
            db.execute("INSERT INTO preferences VALUES ('A', 'NBA')")
        self.fixture.start()
        self.assertEqual({"league": "NBA", "topN": 5}, self.fixture.preferences("A"))
        self.assertEqual(5, self.list_len("A"))

    # AC-7 显式 limit 优先且不回写
    def test_explicit_limit_wins_without_write_back(self):
        self.fixture.save("A", 2)
        self.fixture.save("B", 12)
        self.assertEqual(2, self.list_len("A"))
        self.assertEqual(6, self.list_len("A", 6))
        self.assertEqual(1, self.list_len("A", 1))
        self.assertEqual(3, self.list_len("B", 3))
        self.assertEqual(8, self.list_len("B"))
        self.assertEqual(2, self.fixture.preferences("A")["topN"])

    # AC-8 显式 limit 受比赛数上限约束
    def test_explicit_limit_is_capped_by_available_games(self):
        self.fixture.save("A", 5)
        self.assertEqual(8, self.list_len("A", 20))
        self.assertEqual(8, self.list_len("A", 8))
        self.assertEqual(8, len(self.fixture.recommendations("A", 20)[1]["items"]))

    # AC-9 0 与 21 无效，原值继续有效
    def test_out_of_range_values_are_rejected_and_keep_previous(self):
        self.fixture.save("A", 4)
        self.fixture.save("B", 9)
        for viewer in ("A", "B"):
            for value in (0, 21):
                status, body = self.fixture.save(viewer, value)
                self.assertEqual(400, status, body)
        self.assertEqual(4, self.fixture.preferences("A")["topN"])
        self.assertEqual(4, self.list_len("A"))
        self.assertEqual(9, self.fixture.preferences("B")["topN"])
        self.assertEqual(8, self.list_len("B"))
        self.fixture.restart()
        self.assertEqual(4, self.fixture.preferences("A")["topN"])
        self.assertEqual(9, self.fixture.preferences("B")["topN"])

    # AC-10 首页可配置与回显（HTTP 层验证页面与接口契约）
    def test_homepage_exposes_topn_control(self):
        status, _ = self.fixture.request("/")
        self.assertEqual(200, status)
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        for token in ('id="topn"', 'id="topn-form"', "/api/preferences", "/api/recommendations"):
            self.assertIn(token, page)
        self.fixture.save("A", 3)
        self.assertEqual(3, self.fixture.preferences("A")["topN"])
        self.assertEqual(3, self.list_len("A"))

    # AC-11 既有契约不回归
    def test_existing_contract_still_works(self):
        self.assertIn("league", self.fixture.preferences("A"))
        status, _ = self.fixture.request("/api/preferences?" + urlencode({"viewer": "D"}))
        self.assertEqual(400, status)
        status, _ = self.fixture.request("/")
        self.assertEqual(200, status)
        status, body = self.fixture.request(
            "/api/preferences?" + urlencode({"viewer": "A"}), "PUT", {"league": "NBA"})
        self.assertEqual(200, status, body)
        self.assertEqual({"league": "NBA", "topN": DEFAULT_TOP_N}, body)
        status, _ = self.fixture.request(
            "/api/preferences?" + urlencode({"viewer": "A"}), "PUT", {"league": "NBA", "topN": 6})
        self.assertEqual(200, status)
        self.assertEqual({"league": "NBA", "topN": 6}, self.fixture.preferences("A"))
        status, _ = self.fixture.recommendations("A", 0)
        self.assertEqual(400, status)


if __name__ == "__main__":
    unittest.main()
