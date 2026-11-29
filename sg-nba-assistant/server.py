#!/usr/bin/env python3
"""NBA 观赛助手 · 本地合成数据演示服务（Python 标准库实现，无第三方依赖）。

启动：
    python3 server.py --port 8770
浏览器打开 http://127.0.0.1:8770/
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from nba import data as data_module  # noqa: E402
from nba import live as live_module  # noqa: E402
from nba import preferences as pref_module  # noqa: E402
from nba import recommend as recommend_module  # noqa: E402
from nba.store import Store  # noqa: E402

STATIC_DIR = ROOT / "static"
MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
VIEWER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
MAX_BODY = 8192

DATASET = data_module.Dataset()


class ApiError(Exception):
    def __init__(self, status: int, message: str, field: str | None = None, current=None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.field = field
        self.current = current

    def payload(self) -> dict:
        body = {"ok": False, "error": self.message}
        if self.field:
            body["field"] = self.field
        if self.current is not None:
            body["current"] = self.current
        return body


class Handler(BaseHTTPRequestHandler):
    server_version = "NBAAssistant/1.0"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------------ plumbing
    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, MIME[".json"])

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            raise ApiError(400, "请求体缺失或过大")
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "请求体不是合法 JSON")
        if not isinstance(payload, dict):
            raise ApiError(400, "请求体必须是 JSON 对象")
        return payload

    def viewer(self, query: dict) -> str:
        raw = (query.get("viewer", [None])[0] or self.headers.get("X-Viewer") or "default").strip()
        if not VIEWER_RE.match(raw):
            raise ApiError(400, "viewer 参数不合法（仅允许字母、数字、_ . -，最长 64）")
        return raw

    def preferences_for(self, viewer: str) -> dict:
        saved = self.server.store.get_preferences(viewer)
        merged = dict(pref_module.DEFAULT_PREFERENCES)
        merged.update(saved or {})
        return merged

    def flag(self, query: dict, name: str, default: bool = True) -> bool:
        raw = query.get(name, [None])[0]
        if raw is None:
            return default
        value = str(raw).strip().lower()
        if value in ("1", "true", "yes", "on"):
            return True
        if value in ("0", "false", "no", "off"):
            return False
        raise ApiError(400, f"{name} 只能是 0/1/true/false", field=name)

    def view(self, query: dict) -> str | None:
        raw = query.get("window", [None])[0]
        if raw is None:
            return None
        if raw not in data_module.VIEW_KEYS:
            raise ApiError(400, f"window 只能是 {'/'.join(data_module.VIEW_KEYS)}", field="window")
        return raw

    def recommendations(self, viewer: str, date: str | None, view: str | None = None,
                        include_finished: bool = True) -> dict:
        preferences = self.preferences_for(viewer)
        feedback = self.server.store.get_feedback(viewer)
        target = date or DATASET.current_date
        if target not in DATASET.dates:
            raise ApiError(400, f"日期 {target} 不在合成赛程中", field="date")
        return recommend_module.recommend(
            DATASET, preferences, target, feedback,
            view=view, include_finished=include_finished,
            window_mode="tipoff" if view is not None else "overlap",
        )

    # ------------------------------------------------------------------ routes
    def do_GET(self) -> None:  # noqa: N802
        try:
            path, query = self.route()
            if path in ("/", "/index.html"):
                return self.serve_static("index.html")
            if path.startswith("/static/"):
                return self.serve_static(path[len("/static/"):])
            if path == "/api/health":
                return self.send_json(200, {"ok": True, "service": "nba-assistant", **DATASET.summary()})
            if path == "/api/meta":
                return self.send_json(200, {"ok": True, **DATASET.to_json()})
            if path == "/api/games":
                date = (query.get("date", [DATASET.current_date])[0] or DATASET.current_date)
                if date not in DATASET.dates:
                    raise ApiError(400, f"日期 {date} 不在合成赛程中", field="date")
                return self.send_json(200, {"ok": True, "date": date,
                                             "items": [DATASET.describe(g) for g in DATASET.games_on(date)]})
            if path == "/api/preferences":
                viewer = self.viewer(query)
                return self.send_json(200, {"ok": True, "viewer": viewer,
                                             "preferences": self.preferences_for(viewer)})
            if path == "/api/recommendations":
                viewer = self.viewer(query)
                date = query.get("date", [None])[0]
                view = self.view(query)
                include_finished = self.flag(query, "includeFinished", default=True)
                return self.send_json(200, {"ok": True, **self.recommendations(
                    viewer, date, view, include_finished)})
            if path == "/api/live-scenes":
                return self.send_json(200, {"ok": True, "items": DATASET.scenes})
            if path == "/api/live-advice":
                scene_id = query.get("scene", [DATASET.scenes[0]["id"]])[0]
                scene = DATASET.scene(scene_id)
                if scene is None:
                    raise ApiError(404, f"未知实时场景 {scene_id}", field="scene")
                first = live_module.advise(DATASET, scene)
                if query.get("compare", ["0"])[0] in ("1", "true"):
                    second = live_module.advise(DATASET, scene)
                    return self.send_json(200, {"ok": True, "scene": scene_id, "runs": 2,
                                                 "identical": first == second,
                                                 "first": first, "second": second})
                return self.send_json(200, {"ok": True, "advice": first})
            raise ApiError(404, f"未找到接口 {path}")
        except ApiError as error:
            self.send_json(error.status, error.payload())
        except Exception as error:  # pragma: no cover - 兜底，避免连接悬挂
            self.send_json(500, {"ok": False, "error": f"服务器内部错误：{error}"})

    def do_PUT(self) -> None:  # noqa: N802
        try:
            path, query = self.route()
            if path != "/api/preferences":
                raise ApiError(404, f"未找到接口 {path}")
            viewer = self.viewer(query)
            payload = self.read_json()
            current = self.preferences_for(viewer)
            try:
                merged = pref_module.validate(payload, DATASET, current)
            except pref_module.ValidationError as error:
                return self.send_json(400, {
                    "ok": False,
                    "error": error.message,
                    "field": error.field,
                    "current": error.current,
                    "preferences": current,
                })
            saved = self.server.store.save_preferences(viewer, merged)
            return self.send_json(200, {"ok": True, "viewer": viewer, "preferences": saved,
                                        "recommendation": self.recommendations(viewer, None)})
        except ApiError as error:
            self.send_json(error.status, error.payload())
        except Exception as error:  # pragma: no cover
            self.send_json(500, {"ok": False, "error": f"服务器内部错误：{error}"})

    def do_POST(self) -> None:  # noqa: N802
        try:
            path, query = self.route()
            if path != "/api/feedback":
                raise ApiError(404, f"未找到接口 {path}")
            viewer = self.viewer(query)
            payload = self.read_json()
            game_id = payload.get("gameId")
            action = payload.get("action")
            if not isinstance(game_id, str) or DATASET.game(game_id) is None:
                raise ApiError(400, "gameId 不在合成赛程中", field="gameId")
            if action not in ("not_interested", "watched", "clear"):
                raise ApiError(400, "action 必须是 not_interested / watched / clear", field="action")
            stored_action = None if action == "clear" else action
            self.server.store.set_feedback(viewer, game_id, stored_action)
            date = payload.get("date") or DATASET.game(game_id)["date"]
            return self.send_json(200, {"ok": True, "viewer": viewer, "feedback": {
                "gameId": game_id, "action": action},
                **self.recommendations(viewer, date)})
        except ApiError as error:
            self.send_json(error.status, error.payload())
        except Exception as error:  # pragma: no cover
            self.send_json(500, {"ok": False, "error": f"服务器内部错误：{error}"})

    # ------------------------------------------------------------------ helpers
    def route(self) -> tuple[str, dict]:
        parsed = urlsplit(self.path)
        return parsed.path, parse_qs(parsed.query)

    def serve_static(self, name: str) -> None:
        target = (STATIC_DIR / name).resolve()
        if STATIC_DIR.resolve() not in target.parents and target != STATIC_DIR.resolve():
            raise ApiError(403, "禁止访问该路径")
        if not target.is_file():
            raise ApiError(404, f"静态资源不存在：{name}")
        content_type = MIME.get(target.suffix, "application/octet-stream")
        self._send(200, target.read_bytes(), content_type)


def build_server(port: int = 8770, host: str = "127.0.0.1", db_path: str | None = None,
                 verbose: bool = False) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    server.store = Store(db_path)
    server.verbose = verbose
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="NBA 观赛助手（合成数据）")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--db", default=None, help="状态文件路径，默认 data/state.sqlite")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    server = build_server(args.port, args.host, args.db, args.verbose)
    print(f"NBA 观赛助手已启动：http://{args.host}:{server.server_port}/", flush=True)
    print(f"合成赛程 {len(DATASET.games)} 场，日期 {', '.join(DATASET.dates)}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
