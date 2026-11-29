# 观赛助手 TopN 联调基线

全量数据为固定的合成比赛，不调用外部服务。使用 Python 3.9 或更新版本，在此目录运行：

```sh
NBA_FIXTURE_DB=/tmp/sg-topn-fixture.sqlite python3 server.py
```

浏览器打开 `http://127.0.0.1:8765/?viewer=A`。A、B、C 是相互隔离的测试身份，偏好保存在 SQLite 中。用同一个数据库路径跑新版，可验证跨版本读取偏好。

- `GET /api/preferences?viewer=A` 读偏好，基线只返回 `league`。
- `PUT /api/preferences?viewer=A` 接收 JSON 对象 `{"league":"NBA"}`。
- `GET /api/recommendations?viewer=A` 返回固定顺序的比赛列表，基线默认 5 场，支持显式 `limit`。

此目录供独立 E2E 分支使用。
