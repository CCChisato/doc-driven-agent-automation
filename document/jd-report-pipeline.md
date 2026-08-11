# 某电商平台日报管线

## 生产链路

每天 08:40，Rust 的 `daily-report` 组合服务依次调用 Flask 的四个单工序执行器。Flask 不调度、不拼接跨工序流程；Rust 是唯一编排层。

1. `jd-download` 运行影刀应用“某电商平台供应链报表下载”，只接受本次新增、文件名日期为昨天的“默认横版” xlsx。
2. `jzt-shadowbot-cost-roi` 运行影刀应用“某广告平台cost与ROI获取”，只接受本次任务启动后生成的 `jzt_cost_roi_capture_YYYYMMDD_HHMMSS.json`；`captured_at` 是采集时刻，导入器自动写入并校验 `assume_date = captured_at 本地日期 - 1 天`，只以该业务日期写入 `data/raw/JD.db`。
3. `jd-auto-report` 要求当天和前一天默认横版都存在，先按文件 SHA-256 幂等导入集中 SQLite；制表阶段从 `JD.db` 恢复完整逐单元格原始数据、从 `JD.db` 查询前日销量和某广告平台记录，再校验模板表头并生成 `data/reports/JD/日报-YYYYMMDD.xlsx`。原始 xlsx 仅保留为审计凭据，不是制表读源。
4. `jd-report-screenshot` 通过 Excel 重算并保存正式日报；在临时副本中保留 L 列第一个非空单元格之前的表头及后续 L 列为“上柜”的行，精确导出 `A:L` 到 `data/reports/JD/screenshots/日报-YYYYMMDD-报表.png`。

制表在临时 `*.building-<uuid>.xlsx` 中完成。只有数据库源数据、前日销量和某广告平台记录均完整时，才会原子替换正式日报；失败会删除临时文件，不留下半成品正式日报。写入某广告平台记录时会将 `报表!A4` 固定为业务日，防止模板旧 `TODAY()-1` 公式在历史回补重算时漂移。

任何接口返回 `ok: false`、缺少关键响应字段、原始文件日期不对、JSON 字段为空或不可解析、前日销量缺失、正式日报未落盘或截图不存在，Rust 都会终止任务并记录失败。某广告平台同日金额变化时，仅可用本次已校验的时间戳 JSON 显式更新唯一记录，并在 `data_json` 留下被替换记录 ID 和采集时间；不会以空数据、旧 JSON、非正式文件或“尽力而为”的截图结果继续交付。

## 输入与输出

| 项目 | 位置 | 必需校验 |
| --- | --- | --- |
| 当天默认横版 | `data/raw/JD/默认横版-YYYYMMDD-*.xlsx` | 本次新增、非空、日期为昨天、表头与模板相同 |
| 前一天默认横版 | `data/raw/JD/默认横版-YYYYMMDD-*.xlsx` | 非空、日期比当天源文件早一天 |
| 某广告平台快照 | `data/raw/JD/jzt_cost_roi_capture_YYYYMMDD_HHMMSS.json` | 本次生成、来源为 `shadowbot_jzt_cost_roi`、三项金额可解析 |
| 集中数据库 | `data/raw/JD.db` | 原始横版与某广告平台记录均成功写入 |
| 正式日报 | `data/reports/JD/日报-YYYYMMDD.xlsx` | 非空、正式文件名、ZIP 结构有效 |
| 截图 | `data/reports/JD/screenshots/日报-YYYYMMDD-报表.png` | 非空且由本次截图步骤生成 |

## Flask 执行器边界

| 服务 | 只负责 | 不负责 |
| --- | --- | --- |
| `jd-download` | 运行影刀默认横版应用并验证新 xlsx | 制表、入某广告平台库、截图 |
| `jzt-shadowbot-cost-roi` | 运行影刀某广告平台应用、校验 JSON、写入 SQLite | 下载默认横版、制表、截图 |
| `jd-auto-report` | 校验并导入两个源文件；由 `JD.db` 的原始快照、前日销量和某广告平台记录制作正式日报 | 调浏览器或影刀、截图 |
| `jd-report-from-db` | 恢复指定业务日：只由 `JD.db` 和模板制作正式日报 | 导入 raw、调浏览器或影刀、截图 |
| `jd-backfill-reports` | 扫描所有已入库日期，补齐具备前日原始数据和某广告平台记录、但尚未落盘的日报及截图 | 影刀采集、覆盖已有日报（除非显式 `overwrite=true`） |
| `jd-report-screenshot` | 重算并截图指定正式日报 | 下载、入库、重做日报 |

## 故障恢复

先启动/确认 `start_unattended.bat` 所管理的 8800 与 8799 服务。然后查看可见启动器窗口或 `data/logs/mcp_console.log`，以及 `data/logs/flask_server.log`，定位失败的最后一步，只重试该步骤及其后续步骤。不得调用 Playwright 下载器。

- 默认横版失败：修复影刀登录态或工作流后重跑 `jd-download`，确认新 xlsx 后再继续。
- 某广告平台失败：修复影刀选择器或登录态后重跑 `jzt-shadowbot-cost-roi`，检查新时间戳 JSON 和 SQLite 一致性。已人工产出并确认的单份 JSON 可通过 `daily-report-from-jzt` 的 `capture_path` 参数复用；该测试路径只做 JSON 校验入库、制表和截图，不再运行影刀。
- 某广告平台数据错误：不手改 SQLite。以业务日、cost、快车总订单金额、全站营销全站交易额和复核原因调用 `jzt-manual-cost-roi`，然后仅重跑该业务日的 `jd-report-from-db` 与 `jd-report-screenshot`。
- 制表失败：保留两个原始 xlsx 与错误，修复表头、模板或缺失前日数据后重跑 `jd-auto-report`。若两天 raw 已确认入库、仅需恢复制表，调用 `jd-report-from-db` 并传 `{"report_date":"YYYY-MM-DD"}`；它不读 xlsx、不重跑影刀。
- 批量恢复：调用 `jd-backfill-reports`。它只生成输入完整且尚未落盘的日期，并在响应中逐日说明 `generated`、`skipped_existing` 或 `skipped_unready`；不会以空数据生成日报。
- 截图失败：不重跑下载、影刀或制表；关闭占用的 Excel/WPS 后只重跑 `jd-report-screenshot`。

每日完整恢复由 MCP `run_service` 调用 `daily-report`；单步恢复使用上表的 Flask 端点。接口请求格式见 [Flask API 参考](api-reference.md)。
