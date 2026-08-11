# Flask API 参考

服务由 `server.py` 提供，默认只监听 `http://127.0.0.1:8799`。所有 POST 请求使用 JSON；成功响应通常包含 `ok: true`，业务失败返回 `ok: false` 和 `error`。

## 基础与日报

| 方法 | 路径 | 请求字段 | 用途 |
| --- | --- | --- | --- |
| GET | `/` | 无 | 枚举 Flask 服务描述 |
| GET | `/api/health` | 无 | 健康检查，返回 `{ "ok": true }` |
| POST | `/api/jd-report/build` | `input_file` 必填，`output_file` 可选 | 用模板生成日报 |
| POST | `/api/jd/auto-report` | `input_file`、`prev_file`、`jzt_record` 必填；`output_file`、`validate_manual` 可选 | 严格制表：先把两个源文件幂等写入 `JD.db`，再由数据库原始行、数据库某广告平台记录和模板生成日报 |
| POST | `/api/jd/report-from-db` | `report_date` 必填；`output_file`、`validate_manual` 可选 | 恢复制表：只使用 `JD.db` 的两天原始快照及某广告平台记录，不调用影刀、不读取 raw xlsx |
| POST | `/api/jd/backfill-reports` | `start_date`、`end_date`、`overwrite`、`screenshot` 可选 | 扫描 `JD.db`，批量补齐输入完整但缺失的日报和截图；默认不覆盖已有正式日报 |
| GET | `/api/jd/files` | 无 | 列出原始下载目录中的 xlsx、日期和修改时间 |
| POST | `/api/jd/report-screenshot` | `workbook` 必填；`sheet` 可选，默认 `报表` | Excel 重算并保存正式日报；临时副本只保留表头及 L 列为“上柜”的行，精确导出 `A:L` PNG |
| POST | `/api/jd/report-dingtalk-desktop` | `group`、`send` 可选 | 使用已登录的钉钉桌面端发送昨日截图 |

`/api/jd/auto-report` 示例：

```json
{
  "input_file": "D:\\TeableDB\\data\\raw\\JD\\默认横版-20260804-*.xlsx",
  "prev_file": "D:\\TeableDB\\data\\raw\\JD\\默认横版-20260803-*.xlsx",
  "jzt_record": {"report_date": "2026-08-04", "total_cost": "某金额"}
}
```

`/api/jd/report-from-db` 用于原始文件已入库后的恢复。它会拒绝缺失的业务日、某广告平台快照或前日销量，不能以空数据继续交付：

```json
{"report_date": "2026-08-09"}
```

人工回退示例。金额会按两位小数保存，ROI 由精确十进制公式计算；`reason` 必填，禁止无理由覆盖：

```json
{
  "report_date": "2026-08-09",
  "total_cost": "某金额",
  "fast_car_order_amount": "某金额",
  "all_site_transaction_amount": "某金额",
  "reason": "人工复核某广告平台页面数据"
}
```

## 采集与自动化

| 方法 | 路径 | 请求字段 | 用途 |
| --- | --- | --- | --- |
| POST | `/api/jd/download` | `app_id`、`max_wait` 可选 | 通过影刀下载昨天默认横版；新文件、日期和文件大小必须正确 |
| POST | `/api/jzt/shadowbot-cost-roi` | `report_date`、`max_wait` 可选 | 通过影刀生成本次时间戳 JSON，校验并按业务日期唯一入 SQLite |
| POST | `/api/jzt/manual-cost-roi` | `report_date`、`total_cost`、`fast_car_order_amount`、`all_site_transaction_amount`、`reason` 必填；`operator` 可选 | 影刀读数异常时的人工复核回退，替换同日记录并保留输入、原因和被替换记录审计信息 |
| POST | `/api/tmall/warehouse-download` | `export_wait`、`login_timeout` 可选 | 下载某电商平台品仓明细 |
| GET | `/api/shadowbot/status` | 无 | 查询影刀登录状态 |
| GET | `/api/shadowbot/apps` | 查询参数 `search` 可选 | 列出影刀应用 |
| POST | `/api/shadowbot/task/run` | `app_id` 可选，`wait`、`wait_timeout` 可选 | 启动影刀任务 |
| GET | `/api/shadowbot/task/status` | 查询参数 `task_id` 必填 | 查询影刀任务 |
| POST | `/api/shadowbot/task/stop` | `task_id` 必填 | 停止影刀任务 |

## 钉钉与通用入口

| 方法 | 路径 | 请求字段 | 用途 |
| --- | --- | --- | --- |
| POST | `/api/dingtalk/upload` | `file` 必填；`group` 可选 | 经钉钉开放 API 上传文件到群 |
| POST | `/api/run/<name>` | `args`、`timeout` 可选 | 只适用于注册且具有脚本路径的服务；当前多数服务不支持 |

开放 API 与桌面端发送都是独立能力，当前不由 `daily-report` 自动调用。钉钉所需的环境变量和使用边界见 [钉钉交付](dingtalk.md)。

## 调用约束

- 路径均应为本机允许访问的绝对路径；服务不提供认证，不能暴露到局域网或公网。
- 下载、浏览器、发送和截图均可能耗时。调用方应设置与任务相符的超时，不能在未知状态下盲目重试。
- HTTP 500 表示该工序失败；保留响应中的错误和相关日志，再只重跑该工序与下游工序。不要调用 Playwright 下载器作为回退。
