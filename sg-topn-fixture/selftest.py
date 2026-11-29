"""sg-topn-fixture 自测脚手架（仅标准库）。

在 sg-topn-fixture/ 目录运行：python3 selftest.py
用临时数据库与独立端口启动 server.py，覆盖验收清单中的 F1–F6、F9、F10 与旧库兼容。
每个检查打印 PASS/FAIL 与实测值，任一失败时进程退出码为 1。
"""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GAMES = json.loads((ROOT / "games.json").read_text(encoding="utf-8"))
RESULTS = []


def request(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def count(viewer, limit=None):
    path = "/api/recommendations?viewer=" + viewer + ("" if limit is None else "&limit=" + str(limit))
    status, payload = request("GET", path)
    assert status == 200, (path, status, payload)
    return len(payload["items"])


def check(name, ok, detail):
    RESULTS.append(ok)
    print(("PASS " if ok else "FAIL ") + name + " · " + detail)


class Server:
    def __init__(self, db):
        self.db = db
        self.process = None

    def start(self):
        env = dict(os.environ, NBA_FIXTURE_DB=str(self.db))
        self.process = subprocess.Popen([sys.executable, "server.py", "--port", str(PORT)], cwd=str(ROOT),
                                        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                request("GET", "/api/preferences?viewer=A")
                return
            except OSError:
                time.sleep(0.1)
        raise SystemExit("server did not become ready")

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=15)
        self.process = None


with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    PORT = probe.getsockname()[1]

workdir = Path(tempfile.mkdtemp(prefix="sg-topn-selftest-"))
db = workdir / "topn.sqlite"
server = Server(db)
server.start()

# F1 无保存值时默认 5 条，且顺序与 games.json 前 5 场一致
status, payload = request("GET", "/api/recommendations?viewer=A")
ids = [game["id"] for game in payload["items"]]
check("F1 默认 5 条", status == 200 and len(ids) == 5 and ids == [game["id"] for game in GAMES[:5]],
      "status=%d 条数=%d 顺序=%s" % (status, len(ids), ids))

# F2 可保存 1–20（20 受比赛数上限约束为 8）
saved = []
for value in (1, 20, 7):
    status, payload = request("PUT", "/api/topn?viewer=A", {"topN": value})
    saved.append((value, status, payload, count("A")))
check("F2 可保存 1/20/7", [(s, c) for _, s, _, c in saved] == [(200, 1), (200, 8), (200, 7)]
      and all(s == 200 for _, s, _, _ in saved),
      "保存 1/20/7 后条数=%s" % [c for _, _, _, c in saved])

# F3 A/B/C 三个身份互不影响
request("PUT", "/api/topn?viewer=A", {"topN": 3})
request("PUT", "/api/topn?viewer=B", {"topN": 7})
request("PUT", "/api/topn?viewer=C", {"topN": 20})
first = (count("A"), count("B"), count("C"))
request("PUT", "/api/topn?viewer=B", {"topN": 2})
second = (count("A"), count("B"), count("C"))
check("F3 A/B/C 隔离", first == (3, 7, 8) and second == (3, 2, 8),
      "隔离前=%s 修改 B=2 后=%s" % (str(first), str(second)))

# F5 显式 limit 优先于保存值（A 的保存值为 3）
explicit = {limit: count("A", limit) for limit in (2, 6, 1, 3)}
check("F5 显式 limit 优先", explicit == {2: 2, 6: 6, 1: 1, 3: 3},
      "A 保存 3 时的条数=%s" % explicit)

# F6 列表长度不超过匹配比赛数
request("PUT", "/api/topn?viewer=A", {"topN": 20})
sizes = [count("A"), count("A", 20), count("A", 100)]
status, payload = request("GET", "/api/recommendations?viewer=A&limit=100")
unique = [game["id"] for game in payload["items"]]
check("F6 不超过比赛数", sizes == [8, 8, 8] and len(set(unique)) == len(unique),
      "无 limit / limit=20 / limit=100 条数=%s 唯一 id=%d/%d" % (sizes, len(set(unique)), len(unique)))

# F9 保存 0 或 21 无效，原值继续有效
request("PUT", "/api/topn?viewer=A", {"topN": 7})
rejected = {}
for value in (0, 21, -1, "abc", 1.5, True, None, 7.0):
    status, payload = request("PUT", "/api/topn?viewer=A", {"topN": value})
    rejected[str(value)] = status
status_body, _ = request("PUT", "/api/topn?viewer=A", {"size": 7})
status_extra, _ = request("PUT", "/api/topn?viewer=A", {"topN": 7, "size": 9})
after = count("A")
echoed = request("GET", "/api/topn?viewer=A")[1]
check("F9 0/21 无效且原值保留",
      all(code == 400 for code in rejected.values()) and status_body == 400 and status_extra == 400
      and after == 7 and echoed == {"topN": 7},
      "拒绝状态=%s 缺字段/多字段=%d/%d 尝试后条数=%d 回显=%s"
      % (rejected, status_body, status_extra, after, echoed))

# F10 基线契约不回归
prefs = request("GET", "/api/preferences?viewer=A")
put_prefs = request("PUT", "/api/preferences?viewer=A", {"league": "NBA"})
bad_limit = request("GET", "/api/recommendations?viewer=A&limit=0")
bad_viewer = request("GET", "/api/recommendations?viewer=D")
check("F10 基线契约不回归",
      prefs == (200, {"league": "NBA"}) and put_prefs == (200, {"league": "NBA"})
      and bad_limit[0] == 400 and bad_viewer[0] == 400,
      "preferences=%s 写入=%s limit=0→%d viewer=D→%d"
      % (prefs, put_prefs, bad_limit[0], bad_viewer[0]))

# F4 重启后保存值继续生效（同一 NBA_FIXTURE_DB）
request("PUT", "/api/topn?viewer=A", {"topN": 3})
request("PUT", "/api/topn?viewer=C", {"topN": 20})
server.stop()
server.start()
restarted = (count("A"), count("B"), count("C"))
check("F4 重启后生效", restarted == (3, 2, 8), "重启后 A/B/C 条数=%s" % str(restarted))
server.stop()

# F10/S6 旧库兼容：基线版本写入的 league 在升级后可读，且新字段可用
legacy = workdir / "legacy.sqlite"
with sqlite3.connect(legacy) as conn:
    conn.execute("CREATE TABLE preferences (viewer TEXT PRIMARY KEY, league TEXT NOT NULL)")
    conn.execute("INSERT INTO preferences VALUES ('A', 'NBA')")
server = Server(legacy)
server.start()
legacy_prefs = request("GET", "/api/preferences?viewer=A")
legacy_topn = request("GET", "/api/topn?viewer=A")
saved_legacy = request("PUT", "/api/topn?viewer=A", {"topN": 9})
legacy_after = (request("GET", "/api/preferences?viewer=A")[1], count("A"))
server.stop()
check("F10 旧库兼容", legacy_prefs == (200, {"league": "NBA"}) and legacy_topn == (200, {"topN": 5})
      and saved_legacy == (200, {"topN": 9}) and legacy_after == ({"league": "NBA"}, 8),
      "旧库读 league=%s 默认 topN=%s 保存 9 后=%s" % (legacy_prefs[1], legacy_topn[1], legacy_after))

failed = RESULTS.count(False)
print("\n合计 %d 项，通过 %d，失败 %d" % (len(RESULTS), len(RESULTS) - failed, failed))
sys.exit(1 if failed else 0)
