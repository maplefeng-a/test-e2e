# 观赛助手 TopN 联调基线

全量数据为固定的合成比赛（`games.json`），不调用外部服务、不接入真实比赛数据。使用 Python 3.9 或更新版本，在此目录运行：

```sh
NBA_FIXTURE_DB=/tmp/sg-topn-fixture.sqlite python3 server.py
```

浏览器打开 `http://127.0.0.1:8765/?viewer=A`。A、B、C 是相互隔离的测试身份，偏好保存在 SQLite 中。用同一个数据库路径跑新版，可验证跨版本读取偏好。

## 首页推荐场次 TopN 配置

- 默认 7 场（Issue #13 评论变更，原为 5 场）；用户可保存的取值是 1–20 的整数（`0`、`21`、非整数都返回参数错误）。
- 已明确保存过值（例如 3 或 5）的用户继续按各自的保存值生效，不会被新的默认值覆盖；从未保存过的用户使用新默认 7。
- 保存值按 A、B、C 三个测试身份分开存放；服务重启后继续生效。
- 榜单条数上限始终是匹配到的比赛数（当前 `games.json` 共 8 场，因此保存 20 也只返回 8 场）。
- 首页可配置并保存该值，刷新后回显保存值与对应条数的榜单。
- 推荐接口的显式 `limit` 优先于首页保存值，且不修改保存值。

## 接口

- `GET /api/preferences?viewer=A` 读偏好，返回 `{"league":"NBA","topN":7}`（未保存过时为默认值）。
- `PUT /api/preferences?viewer=A` 接收 JSON 对象，`league` 只接受 `NBA`，`topN` 为 1–20 的整数，两者都是可选字段（可只改其中一项）。返回落库后的 `{"league":"NBA","topN":N}`。
  - 参数非法时返回 400 `{"error":"..."}`，请求不会落库，之前保存的值继续有效。
- `GET /api/recommendations?viewer=A` 返回保存值条数的比赛列表。
- `GET /api/recommendations?viewer=A&limit=N` 使用显式 `limit`（正整数，1 起）；实际条数取 `min(limit, 匹配比赛数)`。
  - 返回 `{"items":[...],"viewer":"A","topN":7,"limitSource":"preference|explicit","applied":N,"available":8}`。
- 非 A、B、C 的 `viewer` 返回 400。

`topN` 也可写成 `top_n`（同一请求里两者不能同时出现）。

## 测试

可重复运行，每个用例使用独立的临时数据库和端口，不依赖上一次运行的残留状态：

```sh
cd sg-topn-fixture && python3 -m unittest -v test_topn_config
```

覆盖：默认 7 条、1 和 20 边界、A/B/C 身份隔离、重启后继续生效、显式 `limit` 优先、榜单上限为匹配比赛数、`0`/`21`/非整数返回 400 且原值有效、重复写入幂等、旧库（只有 `league` 列）原地升级、默认值变更后已保存的 3/5 继续生效。

此目录供独立 E2E 分支使用。