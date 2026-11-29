# 观赛助手 TopN 联调基线

全量数据为固定的合成比赛（`games.json`，8 场），不调用外部服务。使用 Python 3.9 或更新版本，在此目录运行：

```sh
NBA_FIXTURE_DB=/tmp/sg-topn-fixture.sqlite python3 server.py
```

浏览器打开 `http://127.0.0.1:8765/?viewer=A`。A、B、C 是相互隔离的测试身份，偏好保存在 SQLite 中。用同一个数据库路径跑新版，可验证跨版本读取偏好。

## 首页推荐场次 TopN 配置

- 首页有「首页推荐场次（1–20）」输入框和「保存」按钮，保存后列表立即按新值刷新；刷新浏览器后输入框回显已保存值。
- 默认 5 条（从未保存过的身份取该默认值），保存范围 1–20（含边界）。`0`、`21` 等越界值被拒绝（HTTP 400），页面给出可见错误提示，原值继续有效。
- 保存值按测试身份（A/B/C）分别落在 SQLite 的 `preferences` 表，进程重启后继续生效。基线库只有 `league` 列时自动补 `top_n` 列，存量身份取默认值，已有行不丢失。
- 列表长度不超过匹配比赛数（当前 8 场）：保存 20 时只返回 8 场，不补位、不报错。

## 接口

- `GET /api/preferences?viewer=A` 读偏好，返回 `{"league":"NBA","topN":5}`。
- `PUT /api/preferences?viewer=A` 接收 JSON 对象 `{"topN":9}`（也可单独提交 `{"league":"NBA"}`，或两者同时提交），返回保存后的偏好；字段先校验后落库，非法值不改动已保存值。
- `GET /api/recommendations?viewer=A` 按保存值返回列表；带显式 `limit` 时以 `limit` 为准且不回写保存值，`limit` 超出比赛数时按比赛数截断，`limit<1` 返回 400。返回 `items`、`viewer`、`topN`（保存值）、`limitSource`（`preference`/`explicit`）、`applied`、`available`。

## 测试

```sh
cd sg-topn-fixture && python3 -m unittest -v test_topn_config
```

用例以独立子进程和临时 SQLite 库覆盖默认 5 条、1–20 全量保存、A/B/C 隔离、进程重启后生效、基线库跨版本读取、显式 `limit` 优先且不回写、列表不超过比赛场次、`0`/`21` 拒绝并保留原值、首页控件与既有契约不回归。

此目录供独立 E2E 分支使用，只使用合成数据。
