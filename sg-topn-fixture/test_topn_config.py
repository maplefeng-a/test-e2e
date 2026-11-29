"""首页推荐场次 TopN 配置的接口测试（合成数据，可重复运行）。

运行：cd sg-topn-fixture && python3 -m unittest -v test_topn_config
每个用例使用独立临时 SQLite 库与独立端口，重复执行互不影响。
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
DEFAULT_TOP_N = 6
VIEWERS = ("A", "B", "C")


class Fixture:
    """以独立子进程运行 server.py，stop/start 即真实重启。"""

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
                raw = response.read().decode()
                return response.status, json.loads(raw) if raw else None
        except HTTPError as error:
            raw = error.read().decode()
            return error.code, json.loads(raw) if raw else None

    def preferences(self, viewer):
        status, body = self.request("/api/preferences?" + urlencode({"viewer": viewer}))
        self_status = status
        if self_status != 200:
            raise AssertionError("preferences failed: %s %s" % (status, body))
        return body

    def save(self, viewer, value):
        return self.request(
            "/api/preferences?" + urlencode({"viewer": viewer}), "PUT", {"topN": value}
        )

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

    def test_default_is_six_before_any_save(self):
        # 第 2 轮需求：从未保存过 TopN 的身份默认 6 条（第 1 轮为 7 条）。
        self.assertEqual(6, DEFAULT_TOP_N)
        self.assertEqual(6, self.fixture.preferences("A")["topN"])
        self.assertEqual(6, self.list_len("A"))
        status, body = self.fixture.recommendations("A")
        self.assertEqual(200, status, body)
        self.assertEqual(6, body["topN"])
        self.assertEqual("preference", body["limitSource"])
        for viewer in VIEWERS:
            self.assertEqual(6, self.fixture.preferences(viewer)["topN"])

    def test_saved_three_and_five_keep_their_values(self):
        # 已明确保存的 B=3、C=5 不被新默认 6 覆盖，重启后仍为 3/5。
        for viewer, value in (("B", 3), ("C", 5)):
            status, body = self.fixture.save(viewer, value)
            self.assertEqual(200, status, body)
            self.assertEqual(value, body["topN"])
        self.fixture.restart()
        self.assertEqual(3, self.fixture.preferences("B")["topN"])
        self.assertEqual(3, self.list_len("B"))
        self.assertEqual(5, self.fixture.preferences("C")["topN"])
        self.assertEqual(5, self.list_len("C"))
        # 从未保存过的 A 用新默认值 6。
        self.assertEqual(6, self.fixture.preferences("A")["topN"])
        self.assertEqual(6, self.list_len("A"))

    def test_saves_one_seven_twenty_within_range(self):
        for value in (1, 7, 20):
            status, body = self.fixture.save("A", value)
            self.assertEqual(200, status, body)
            self.assertEqual(value, body["topN"])
            self.assertEqual(value, self.fixture.preferences("A")["topN"])
            self.assertEqual(min(value, AVAILABLE), self.list_len("A"))

    def test_viewers_are_isolated(self):
        for viewer, value in (("A", 7), ("B", 3), ("C", 12)):
            status, body = self.fixture.save(viewer, value)
            self.assertEqual(200, status, body)
        for viewer, value in (("A", 7), ("B", 3), ("C", 12)):
            self.assertEqual(value, self.fixture.preferences(viewer)["topN"])
            # 列表长度不超过匹配比赛数（12 场合成比赛）。
            self.assertEqual(min(value, AVAILABLE), self.list_len(viewer))
        self.fixture.save("B", 9)
        self.assertEqual(7, self.fixture.preferences("A")["topN"])
        self.assertEqual(12, self.fixture.preferences("C")["topN"])

    def test_values_survive_process_restart(self):
        for viewer, value in (("A", 7), ("B", 3), ("C", 12)):
            self.fixture.save(viewer, value)
        before = self.fixture.base_url
        self.fixture.restart()
        self.assertNotEqual(before, self.fixture.base_url)
        for viewer, value in (("A", 7), ("B", 3), ("C", 12)):
            self.assertEqual(value, self.fixture.preferences(viewer)["topN"])
            self.assertEqual(min(value, AVAILABLE), self.list_len(viewer))

    def test_explicit_limit_wins_for_unsaved_viewer_without_writing_back(self):
        # 未保存身份默认 6，显式 limit=9 优先且不回写保存值。
        status, body = self.fixture.recommendations("A", limit=9)
        self.assertEqual(200, status, body)
        self.assertEqual(9, len(body["items"]))
        self.assertEqual("explicit", body["limitSource"])
        self.assertEqual(6, body["topN"])
        self.assertEqual(6, self.fixture.preferences("A")["topN"])
        self.assertEqual(6, self.list_len("A"))

    def test_explicit_limit_wins_and_keeps_saved_value(self):
        self.fixture.save("A", 7)
        status, body = self.fixture.recommendations("A", limit=3)
        self.assertEqual(200, status, body)
        self.assertEqual(3, len(body["items"]))
        self.assertEqual("explicit", body["limitSource"])
        self.assertEqual(7, body["topN"])
        status, body = self.fixture.recommendations("A", limit=12)
        self.assertEqual(200, status, body)
        self.assertEqual(12, len(body["items"]))
        self.assertEqual(7, self.fixture.preferences("A")["topN"])

    def test_list_never_exceeds_matched_games(self):
        # 只有 12 场合成比赛，保存 20 时不补位、不报错。
        self.fixture.save("A", 20)
        status, body = self.fixture.recommendations("A")
        self.assertEqual(200, status, body)
        self.assertLessEqual(len(body["items"]), AVAILABLE)
        self.assertEqual(AVAILABLE, body["applied"])
        status, body = self.fixture.recommendations("A", limit=20)
        self.assertEqual(200, status, body)
        self.assertEqual(AVAILABLE, len(body["items"]))

    def test_zero_and_twenty_one_are_rejected_and_keep_old_value(self):
        self.fixture.save("A", 7)
        for invalid in (0, 21, -1, 100):
            status, body = self.fixture.save("A", invalid)
            self.assertEqual(400, status, body)
            self.assertIn("error", body)
            self.assertEqual(7, self.fixture.preferences("A")["topN"])
            self.assertEqual(7, self.list_len("A"))

    def test_legacy_db_without_top_n_column_is_migrated(self):
        # 旧库只有 league 列：启动时补 top_n 列，存量身份取默认 6，不因缺列报错。
        self.fixture.stop()
        db = sqlite3.connect(str(self.fixture.db_path))
        db.execute("DROP TABLE IF EXISTS preferences")
        db.execute("CREATE TABLE preferences (viewer TEXT PRIMARY KEY, league TEXT NOT NULL)")
        db.execute("INSERT INTO preferences (viewer, league) VALUES ('A', 'NBA')")
        db.commit()
        db.close()
        self.fixture.start()
        self.assertEqual(6, self.fixture.preferences("A")["topN"])
        status, body = self.fixture.save("A", 3)
        self.assertEqual(200, status, body)
        self.assertEqual(3, self.fixture.preferences("A")["topN"])
        self.assertEqual(3, self.list_len("A"))

    def test_invalid_limit_is_rejected(self):
        self.fixture.save("A", 7)
        for invalid in (0, 21):
            status, body = self.fixture.recommendations("A", limit=invalid)
            self.assertEqual(400, status, body)
        self.assertEqual(7, self.list_len("A"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
