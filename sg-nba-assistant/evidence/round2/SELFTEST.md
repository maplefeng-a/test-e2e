# 第 2 轮自测报告：首页体验修整（Issue #22）

- 基线：第 1 轮已验收提交 `0ffee4f8e82396c3ba532aee9ced624bb60489f5`（PR #23 原分支 `feat/issue-22-sg-nba-assistant-20261129`，base `e2e/sg-topn-ticket-20261129`）
- 交付：同一 PR、同一分支追加提交，本轮最新完整 SHA 见 PR 头部与正式 Result 摘要
- 数据：仓库内合成数据 `data/*.json`（25 场，5 个比赛日，未开始 19 / 进行中 2 / 已结束 4），全程不访问外部赛事服务、不需要任何凭据
- 判定：每条只判 PASS / FAIL，附命令与证据文件

## 1. 启动方法

```sh
cd sg-nba-assistant
python3 server.py --port 8770
# 打开 http://127.0.0.1:8770/
```

Python 3.9+，仅标准库；可选 `--db <路径>`（默认 `data/state.sqlite`）、`--verbose`。首次打开为新 viewer（默认 TopN=5）。

## 2. 自测命令与结果

```sh
cd sg-nba-assistant

# 全部自测：91 passed
python3 -m pytest tests -q

# 本轮新增（接口）：9 passed
python3 -m pytest tests/test_round2_api.py -q

# 本轮新增（浏览器）：14 passed，截图写入 evidence/round2/<条目ID>/
python3 -m pytest tests/test_round2_ui.py -q
```

- 总计：**91 passed**（第 1 轮 55 接口/算法 + 13 浏览器，本轮 +9 接口 +14 浏览器）
- 环境：Python 3.11 + pytest 8.4.2 + Playwright 1.63（Chromium，headless），Linux 容器
- 浏览器用例均为真实 `server.py` 子进程 + 真实 Chromium；截图取自页面顶部（`scrollY=0`，视口截图，非 fullPage）

## 3. 必验项 1：首页首屏

| 条目 | 结论 | 实测要点 | 证据 |
| --- | --- | --- | --- |
| A1 推荐与筛选优先、偏好次要 | PASS | `main > section` 顺序为 `reco-section → preferences-panel → live-panel`；筛选条与首卡均在偏好面板之前；偏好 `<details>` 默认不收开（`open=false`，表单不渲染），只留一行摘要 + 展开入口 | `evidence/round2/A1/A1-1440x900.png`、`A1-705x900.png`、`A1-dom-order.json` |
| A2 首卡三要素无需滚动 | PASS | 1440×900 / 705×900 / 390×844 / 360×800 四视口首卡 `y≥0` 且 `y+height ≤ 视口高`（360×800 实测首卡 y=343.75、高 297.67、底 641.4 < 800）；对阵含双方队名与 `vs`、状态与 `HH:MM` 开赛时间、综合分形如 `41.2` 且等于接口 `score` | `evidence/round2/A2/A2-<视口>.png`、`A2-<视口>.json` |
| A3 无横向滚动 | PASS | 四视口 `documentElement.scrollWidth = body.scrollWidth = innerWidth`（1440/705/390/360），展开首卡评分明细后复测仍相等 | `A2-<视口>.json` 的 `metricsBefore` / `metricsAfterExpand`、`A2-<视口>-breakdown.png` |
| A4 窄窗不先堆偏好表单 | PASS | 390×844、360×800 首屏内 `prefs-form` 未渲染（折叠 + 表单 `display:none`），首屏只出现筛选条与推荐卡 | `A2-390x844.png`、`A2-360x800.png` |
| A5 筛选控件首屏可操作 | PASS | 比赛日下拉、四项快捷时段、含已结束开关在四视口均落在首屏（`y+height ≤ 视口高`）、可点，点击后状态与结果同步变化 | `A2-<视口>.json` 的 `filters`、`B2/*.png` |

## 4. 必验项 2：榜单筛选与偏好

| 条目 | 结论 | 实测要点 | 证据 |
| --- | --- | --- | --- |
| B1 日期筛选独立可用 | PASS | 新 viewer 未保存偏好，`2026-11-29` → `2026-11-30` 卡片 id 集合变化，日期控件回显为选中日期 | `evidence/round2/B1/B1-date-switch.json`、`B1-after-20261130.png` |
| B2 四项快捷时段可用且改变结果 | PASS | `全部/按偏好/今晚/明早` 均可点，任一时刻 `aria-pressed=true` 仅 1 项；每项显示区间（不限 / 跟随偏好 / 19:00–23:30 / 06:00–12:00）；`今晚` 匹配 5 场（19:00、19:30、20:30、21:00、23:30），`明早` 匹配 2 场（09:30、10:30），返回卡片开赛时间均落在声明区间内；四项产生 3 种不同结果集 | `B2-windows.json`、`B2-all.png`、`B2-pref.png`、`B2-evening.png`、`B2-morning.png` |
| B3 含已结束开关生效 | PASS | 默认开启时出现 `已结束` 卡；关闭后 `status=final` 卡数为 0，匹配数 8→7（`meta.finishedHidden=1`）；`2026-11-28`（全部已结束）关闭后 0 场、开启后 3 场 | `B3-statuses.json`、`B3-20261129-off.png` |
| B4 空结果提示 | PASS | `2026-11-28` + 关闭「含已结束」→ 页面显示「当前筛选下没有匹配的比赛 … 匹配 0 场」，无残留卡片，接口 `meta.matching=0` | `B4-empty.json`、`B4-20261128-no-final.png` |
| B5 筛选不写入已保存偏好 | PASS | 保存偏好后连续切换 3 个日期 × 4 个时段 × 开关（24 次请求），`GET /api/preferences` 前后深度相等；刷新后偏好摘要文本不变 | `B5-preferences.json`、`B5-after-filters.png` |
| B6 偏好保存、刷新回显 | PASS | 保存主队/球星/条数后摘要同步；刷新后回显一致（`topN=20`、摘要含「北城飞鸟/林北」）；重启保留由第 1 轮接口用例 `test_saved_preferences_survive_reload_and_restart` 覆盖 | `B6-topn-1.png` |
| B7 TopN 范围与非法输入 | PASS | `1` → 显示 1 条；`20` → 显示 `min(20, 匹配数)`；`0`/`21`/`abc` 均提示「1–20」且输入框与已保存值保持 20 | `B7-topn.json`、`B7-invalid-topn.png` |

## 5. 必验项 3：综合分与评分明细

| 条目 | 结论 | 实测要点 | 证据 |
| --- | --- | --- | --- |
| C1 卡面综合分 | PASS | 卡面「综合分」为 1 位小数（正则 `^\d{1,3}\.\d$`），严格等于接口 `score` | `C1-card-score.png` |
| C2 明细可展开 / 收起 | PASS | 默认收起（`aria-expanded=false`、面板隐藏）；点击展开（`true` + 可见），再点收起；展开后 A3 仍成立 | `C2-expanded.png` |
| C3 明细分项完整 | PASS | 明细行 = 接口 `factors` 全集 + 「热门关注」+（有反馈时）「反馈扣分」，每行含名称、分值、理由文本；不只展示前 4 条理由 | `C3-breakdown.json`、`C3-rows.png` |
| C4 合计与卡面一致 | PASS | 合计行 = 卡面综合分（同 1 位小数）；行和与合计差值 ≤ 0.1；`round(Σdelta + 关注度×0.15 + 反馈扣分, 1)` 重算等于卡面分（示例 `g-20261129-04`：18.0+10.0+13.2=41.2） | `C3-breakdown.json` |
| C5 反馈负贡献可见且分数同步 | PASS | `g-20261129-04`：标记前 41.2 → 不感兴趣出现 `-60.0` 扣分行、卡面 −18.8（差 60.0）→ 改为已观看为 `-25.0`、16.2（差 25.0）→ 取消标记扣分行消失、恢复 41.2 | `C5-scores.json`、`C5-not-interested.png`、`C5-watched.png`、`C5-cleared.png` |
| C6 分项可追溯当前算法 | PASS | 明细与 `nba/recommend.py` 的 `WEIGHTS`（18/12/10/8/15/10/6）、`POPULARITY_FACTOR=0.15`、`FEEDBACK_PENALTY`（−60/−25）、`round(x,1)` 一致；本轮**未调整任何权重**，只把完整明细暴露到界面 | `C3-breakdown.json`、用例 `test_every_base_factor_appears_on_some_card` |

## 6. 回归抽检

| 条目 | 结论 | 证据 |
| --- | --- | --- |
| R1 反馈标记仍生效 | PASS | `R1-feedback.png`（标记后卡片出现「已标记不感兴趣」且「已反馈标记」区可见） |
| R2 实时建议面板仍可用 | PASS | `R2-live-advice.png`、`R2-signature.json`（同场景两次请求 `signature` 相同） |

## 7. 本轮改动点（相对第 1 轮）

- 首页结构：`main` 内改为「筛选条 + 推荐列表」优先，偏好面板折叠后置于次要位置（桌面右侧栏、窄屏列表之后），首屏不再出现整张偏好表单。
- 新增榜单筛选：`GET /api/recommendations` 支持 `window=all|pref|evening|morning` 与 `includeFinished=0|1`，仅影响本次结果、不写偏好；`/api/meta` 增加 `viewWindows`。
- 卡片新增「综合分」与可展开「评分明细」：接口返回 `breakdown{rows,total,formula}`，含全部基础分项、热门关注（两位小数）与反馈扣分。
- 前端修复并发筛选竞态（过期响应丢弃），保证连续快速切换筛选时界面与最后一次选择一致。
- 权重、数据、算法口径均未改变。

## 8. 已知限制

- 综合分在叠加「不感兴趣 −60」后可能为负（分项原始分值本身较小），属算法既有口径，本轮未调整权重。
- 「今晚/明早」按开赛时间落点判定，与偏好「可观看时段」的区间交集口径不同，界面上已分别标注区间说明。
- 截图统一为视口截图（不拼接、不裁掉可视区域），未做全页长图。