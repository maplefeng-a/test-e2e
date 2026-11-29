"""观赛助手首页推荐场次 TopN 配置（合成数据 fixture）。

只使用 games.json 中的固定合成比赛和本地 SQLite 偏好库，不访问任何外部服务或真实赛事数据。
偏好按测试身份（A/B/C）分别保存，进程重启后从同一个 SQLite 文件继续生效。
"""

import argparse
import json
import os
import re
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
GAMES = json.loads((ROOT / "games.json").read_text(encoding="utf-8"))
DB = os.environ.get("NBA_FIXTURE_DB", "/tmp/sg-topn-fixture.sqlite")

DEFAULT_TOP_N = 5
MIN_TOP_N = 1
MAX_TOP_N = 20
VIEWERS = ("A", "B", "C")
INTEGER = re.compile(r"[+-]?[0-9]{1,9}")


class ApiError(Exception):
    """请求参数不合法：按 400 返回，且不改动已保存的偏好。"""


def connect():
    """打开偏好库；基线库（只有 league 列）就地补 top_n 列并给存量行填默认值。"""
    db = sqlite3.connect(DB)
    db.execute(
        "CREATE TABLE IF NOT EXISTS preferences ("
        "viewer TEXT PRIMARY KEY, league TEXT NOT NULL, "
        "top_n INTEGER NOT NULL DEFAULT %d)" % DEFAULT_TOP_N
    )
    columns = {row[1] for row in db.execute("PRAGMA table_info(preferences)")}
    if "top_n" not in columns:
        db.execute("ALTER TABLE preferences ADD COLUMN top_n INTEGER NOT NULL DEFAULT %d" % DEFAULT_TOP_N)
    db.execute("UPDATE preferences SET top_n = ? WHERE top_n IS NULL", (DEFAULT_TOP_N,))
    db.commit()
    return db


def parse_integer(value, name):
    if isinstance(value, bool) or value is None:
        raise ApiError("%s must be an integer" % name)
    if isinstance(value, int):
        return value
    if isinstance(value, str) and INTEGER.fullmatch(value.strip()):
        return int(value.strip())
    raise ApiError("%s must be an integer" % name)


def validate_top_n(value, name="topN"):
    """保存值只接受 1-20 的整数；0、21 及非整数一律拒绝。"""
    top_n = parse_integer(value, name)
    if not MIN_TOP_N <= top_n <= MAX_TOP_N:
        raise ApiError("%s must be an integer between %d and %d" % (name, MIN_TOP_N, MAX_TOP_N))
    return top_n


def validate_limit(value):
    """显式 limit 需为正整数；上界由匹配比赛数截断，不报错。"""
    limit = parse_integer(value, "limit")
    if limit < 1:
        raise ApiError("limit must be positive")
    return limit


def read_preferences(viewer):
    """读保存值；历史脏值兜底为默认值，保证返回值始终落在 1-20。"""
    with closing(connect()) as db:
        row = db.execute("SELECT league, top_n FROM preferences WHERE viewer = ?", (viewer,)).fetchone()
    if row is None:
        return {"league": "NBA", "topN": DEFAULT_TOP_N}
    try:
        top_n = validate_top_n(row[1])
    except ApiError:
        top_n = DEFAULT_TOP_N
    return {"league": row[0], "topN": top_n}


def write_preferences(viewer, league=None, top_n=None):
    """写入已校验的偏好；未提交的字段沿用当前值。"""
    with closing(connect()) as db:
        row = db.execute("SELECT league, top_n FROM preferences WHERE viewer = ?", (viewer,)).fetchone()
        league = league if league is not None else (row[0] if row else "NBA")
        top_n = top_n if top_n is not None else (row[1] if row else DEFAULT_TOP_N)
        db.execute(
            "INSERT INTO preferences (viewer, league, top_n) VALUES (?, ?, ?) "
            "ON CONFLICT(viewer) DO UPDATE SET league = excluded.league, top_n = excluded.top_n",
            (viewer, league, top_n),
        )
        db.commit()
    return {"league": league, "topN": top_n}


def applied_count(limit):
    """实际返回条数不超过匹配比赛数：不补位、不报错。"""
    return max(0, min(limit, len(GAMES)))


class Handler(BaseHTTPRequestHandler):
    server_version = "SgTopNFixture/1"

    def reply(self, status, body, content_type="application/json; charset=utf-8"):
        data = json.dumps(body, ensure_ascii=False).encode() if not isinstance(body, bytes) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def route(self):
        path = urlsplit(self.path)
        query = parse_qs(path.query)
        viewer = query.get("viewer", ["A"])[0]
        if viewer not in VIEWERS:
            raise ApiError("unknown synthetic viewer")
        return path.path, query, viewer

    def do_GET(self):
        try:
            path, query, viewer = self.route()
            if path == "/":
                return self.reply(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/preferences":
                return self.reply(200, read_preferences(viewer))
            if path == "/api/recommendations":
                top_n = read_preferences(viewer)["topN"]
                if "limit" in query:
                    # 显式 limit 优先，且不写回保存值。
                    limit = validate_limit(query["limit"][0])
                    source = "explicit"
                else:
                    limit = top_n
                    source = "preference"
                items = GAMES[:applied_count(limit)]
                return self.reply(200, {
                    "items": items,
                    "viewer": viewer,
                    "topN": top_n,
                    "limitSource": source,
                    "applied": len(items),
                    "available": len(GAMES),
                })
            self.reply(404, {"error": "not found"})
        except ApiError as error:
            self.reply(400, {"error": str(error)})
        except (TypeError, ValueError) as error:
            self.reply(400, {"error": str(error)})

    def do_PUT(self):
        try:
            path, _, viewer = self.route()
            if path != "/api/preferences":
                return self.reply(404, {"error": "not found"})
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("invalid request size")
            try:
                body = json.loads(self.rfile.read(size))
            except ValueError as error:
                raise ApiError("invalid JSON body: %s" % error)
            if not isinstance(body, dict):
                raise ApiError("request body must be a JSON object")
            # 先校验全部字段再落库：非法请求不会改动已保存的值。
            league = None
            if "league" in body:
                if body["league"] != "NBA":
                    raise ApiError("synthetic fixture accepts the NBA league only")
                league = "NBA"
            top_n = None
            if "topN" in body:
                top_n = validate_top_n(body["topN"])
            if league is None and top_n is None:
                raise ApiError("request body must contain league or topN")
            self.reply(200, write_preferences(viewer, league, top_n))
        except ApiError as error:
            self.reply(400, {"error": str(error)})
        except (TypeError, ValueError) as error:
            self.reply(400, {"error": str(error)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8765, type=int)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print("http://127.0.0.1:%d" % server.server_port, flush=True)
        server.serve_forever()
