# 观赛助手 TopN 联调基线

全量数据为固定的合成比赛，不调用外部服务。使用 Python 3.9 或更新版本，在此目录运行：

```sh
NBA_FIXTURE_DB=/tmp/sg-topn-fixture.sqlite python3 server.py
```

浏览器打开 `http://127.0.0.1:8765/?viewer=A`。A、B、C 是相互隔离的测试身份，偏好保存在 SQLite 中。用同一个数据库路径跑新版，可验证跨版本读取偏好。

- `GET /api/preferences?viewer=A` 读偏好，返回 `league`。
- `PUT /api/preferences?viewer=A` 接收 JSON 对象 `{"league":"NBA"}`。
- `GET /api/topn?viewer=A` 读首页推荐场次条数，返回 `{"topN":7}`；未保存过时为默认 7。
- `PUT /api/topn?viewer=A` 接收 JSON 对象 `{"topN":7}`，`topN` 必须是 1–20 的整数，按 viewer 分别保存。
- `GET /api/recommendations?viewer=A` 返回固定顺序的比赛列表，长度取 `min(limit 或保存值, 匹配比赛数)`。

## 条数优先级与边界

1. 显式 `limit` 优先于保存值；`limit` 不大于 0 或不是整数时按基线语义返回 400。
2. 没有 `limit` 时用该 viewer 的保存值，没有保存值时为默认 7。默认值调整只影响从未保存过的身份，已保存 3、5 等值继续按保存值生效。
3. 结果条数不超过当前匹配的比赛数（`games.json` 全量 8 场），超出时截断，不补占位条目。
4. `PUT /api/topn` 的 `topN` 为 0、21、负数、小数、非整数或字段不符时返回 400，已保存值保持不变。

## 存储与兼容

`preferences` 表在原 `viewer`/`league` 基础上新增可空列 `top_n`；启动时若缺该列会用 `ALTER TABLE` 补齐，不删表、不清空数据。基线版本写入的旧库可直接用新版启动，`league` 读取行为不变，尚未保存条数的 viewer 读到当前默认值（7）。

## 自测

```sh
python3 selftest.py
```

自测用临时数据库和独立端口启动 `server.py`，覆盖默认 7 条、已保存 3/5 条保留、可保存范围、A/B/C 隔离、重启生效、显式 `limit` 优先、不超过比赛数、0/21 拒绝且原值保留、基线契约不回归与旧库兼容。

此目录供独立 E2E 分支使用。
