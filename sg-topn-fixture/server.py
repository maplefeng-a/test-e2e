import argparse
import json
import os
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
GAMES = json.loads((ROOT / "games.json").read_text(encoding="utf-8"))
DB = os.environ.get("NBA_FIXTURE_DB", "/tmp/sg-topn-fixture.sqlite")
VIEWERS = {"A", "B", "C"}
DEFAULT_TOP_N = 7
MIN_TOP_N = 1
MAX_TOP_N = 20


def connect():
    db = sqlite3.connect(DB)
    db.execute("CREATE TABLE IF NOT EXISTS preferences (viewer TEXT PRIMARY KEY, league TEXT NOT NULL)")
    columns = {row[1] for row in db.execute("PRAGMA table_info(preferences)")}
    if "top_n" not in columns:
        db.execute("ALTER TABLE preferences ADD COLUMN top_n INTEGER")
    return db


def preferences(viewer, league=None):
    with connect() as db:
        if league is not None:
            db.execute("INSERT INTO preferences (viewer, league) VALUES (?, ?) "
                       "ON CONFLICT(viewer) DO UPDATE SET league = excluded.league",
                       (viewer, league))
        row = db.execute("SELECT league FROM preferences WHERE viewer = ?", (viewer,)).fetchone()
    return {"league": row[0] if row else "NBA"}


def top_n(viewer, value=None):
    with connect() as db:
        if value is not None:
            db.execute("INSERT INTO preferences (viewer, league, top_n) VALUES (?, 'NBA', ?) "
                       "ON CONFLICT(viewer) DO UPDATE SET top_n = excluded.top_n", (viewer, value))
        row = db.execute("SELECT top_n FROM preferences WHERE viewer = ?", (viewer,)).fetchone()
    saved = row[0] if row else None
    return {"topN": DEFAULT_TOP_N if saved is None else saved}


def validate_top_n(body):
    if not isinstance(body, dict) or set(body) != {"topN"}:
        raise ValueError('body must be {"topN": <integer between 1 and 20>}')
    value = body["topN"]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("topN must be an integer between 1 and 20")
    if not MIN_TOP_N <= value <= MAX_TOP_N:
        raise ValueError("topN must be between 1 and 20")
    return value


def recommendation_limit(viewer, query):
    limit = int(query.get("limit", [str(top_n(viewer)["topN"])])[0])
    if limit < 1:
        raise ValueError("limit must be positive")
    return min(limit, len(GAMES))


class Handler(BaseHTTPRequestHandler):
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
            raise ValueError("unknown synthetic viewer")
        return path.path, query, viewer

    def do_GET(self):
        try:
            path, query, viewer = self.route()
            if path == "/":
                return self.reply(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/preferences":
                return self.reply(200, preferences(viewer))
            if path == "/api/topn":
                return self.reply(200, top_n(viewer))
            if path == "/api/recommendations":
                return self.reply(200, {"items": GAMES[:recommendation_limit(viewer, query)]})
            self.reply(404, {"error": "not found"})
        except (TypeError, ValueError) as error:
            self.reply(400, {"error": str(error)})

    def do_PUT(self):
        try:
            path, _, viewer = self.route()
            if path not in {"/api/preferences", "/api/topn"}:
                return self.reply(404, {"error": "not found"})
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("invalid request size")
            body = json.loads(self.rfile.read(size))
            if path == "/api/topn":
                return self.reply(200, top_n(viewer, validate_top_n(body)))
            if body != {"league": "NBA"}:
                raise ValueError("baseline accepts the NBA league only")
            self.reply(200, preferences(viewer, body["league"]))
        except (TypeError, ValueError) as error:
            self.reply(400, {"error": str(error)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8765, type=int)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
