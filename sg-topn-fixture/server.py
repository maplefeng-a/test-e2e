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


def preferences(viewer, league=None):
    with sqlite3.connect(DB) as db:
        db.execute("CREATE TABLE IF NOT EXISTS preferences (viewer TEXT PRIMARY KEY, league TEXT NOT NULL)")
        if league is not None:
            db.execute("INSERT INTO preferences VALUES (?, ?) ON CONFLICT(viewer) DO UPDATE SET league = excluded.league",
                       (viewer, league))
        row = db.execute("SELECT league FROM preferences WHERE viewer = ?", (viewer,)).fetchone()
    return {"league": row[0] if row else "NBA"}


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
        if viewer not in {"A", "B", "C"}:
            raise ValueError("unknown synthetic viewer")
        return path.path, query, viewer

    def do_GET(self):
        try:
            path, query, viewer = self.route()
            if path == "/":
                return self.reply(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/preferences":
                return self.reply(200, preferences(viewer))
            if path == "/api/recommendations":
                limit = int(query.get("limit", ["5"])[0])
                if limit < 1:
                    raise ValueError("limit must be positive")
                return self.reply(200, {"items": GAMES[:limit]})
            self.reply(404, {"error": "not found"})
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
            body = json.loads(self.rfile.read(size))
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
