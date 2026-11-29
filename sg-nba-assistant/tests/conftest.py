"""pytest 公共夹具：在隔离端口 + 临时数据库上启动真实 HTTP 服务。"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server:
    """以子进程方式启动 server.py，便于验证「重启后仍保留」。"""

    def __init__(self, db_path: Path, log_path: Path | None = None) -> None:
        self.db_path = Path(db_path)
        self.log_path = log_path or self.db_path.with_suffix(".log")
        self.port = free_port()
        self.proc: subprocess.Popen | None = None

    def start(self) -> "Server":
        env = dict(os.environ, NBA_ASSISTANT_DB=str(self.db_path))
        log = open(self.log_path, "ab")
        self.proc = subprocess.Popen(
            [sys.executable, "server.py", "--port", str(self.port)],
            cwd=str(ROOT),
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                if self.request("GET", "/api/health")[0] == 200:
                    return self
            except (urllib.error.URLError, ConnectionError, OSError):
                time.sleep(0.05)
            if self.proc.poll() is not None:
                raise RuntimeError(f"服务提前退出，日志：{self.log_path}")
        raise RuntimeError("服务启动超时")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover
                self.proc.kill()
                self.proc.wait(timeout=5)

    # ---------------------------------------------------------------- requests
    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def request(self, method: str, path: str, payload: dict | None = None):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.url(path), data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                raw = response.read()
                body = json.loads(raw) if raw else {}
                return response.status, body
        except urllib.error.HTTPError as error:
            raw = error.read()
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:  # pragma: no cover
                body = {"raw": raw.decode("utf-8", "replace")}
            return error.code, body

    def get(self, path: str):
        return self.request("GET", path)

    def put(self, path: str, payload: dict):
        return self.request("PUT", path, payload)

    def post(self, path: str, payload: dict):
        return self.request("POST", path, payload)

    # ----------------------------------------------------------------- helpers
    def recommendations(self, viewer: str = "tester", date: str | None = None) -> dict:
        query = f"/api/recommendations?viewer={viewer}"
        if date:
            query += f"&date={date}"
        status, body = self.get(query)
        assert status == 200, body
        return body

    def save_preferences(self, viewer: str, **fields) -> tuple[int, dict]:
        return self.put(f"/api/preferences?viewer={viewer}", fields)


@pytest.fixture()
def server(tmp_path):
    instance = Server(tmp_path / "state.sqlite").start()
    yield instance
    instance.stop()