# 某电商平台零碎数据采集

影刀应用“某电商平台零碎数据采集”的第 51 步“Python 代码段”负责将三个页面指标同时保存为原始快照和 SQLite 记录。页面导航与元素选择保留在前 1 至 50 步，数据入库逻辑不得通过手工改数据库替代。

## 输入与业务日期

| 影刀变量 | 业务含义 | 数据库字段 |
| --- | --- | --- |
| `支付金额` | 某电商平台超市明细查询的支付金额（剔退款） | `payment_amount` |
| `数据总览_消耗` | 某推广平台数据总览消耗 | `overview_cost` |
| `数据总览_直接成交金额` | 某推广平台数据总览直接成交金额 | `overview_direct_transaction_amount` |
| `昨天日期` | 运行日减一天，格式 `YYYY-MM-DD` | `report_date` |

三个金额均必须能解析为唯一金额。页面值为空、包含多个无法判定的金额或日期格式错误时，工作流直接失败，不创建不完整记录。

## 落盘与数据库

- 原始快照：`D:\TeableDB\data\raw\TM\tmall_misc_metrics_capture_YYYYMMDD_HHMMSS.json`
- 数据库：`D:\TeableDB\data\raw\TM.db`
- 表：`tmall_misc_metric_records`
- 唯一约束：`(report_date, source)`，其中当前来源固定为 `shadowbot_tmall_misc_data`。

同一业务日重跑时，保留同一行主键并以最新成功采集结果更新金额、`collected_at`、`updated_at` 和 `data_json`。金额字段以两位小数的 `TEXT` 存储，避免浮点误差；`data_json` 同时保留页面原始文本和规范化金额，供后续新增字段或回溯核对。

| 字段 | 用途 |
| --- | --- |
| `id` | UUID 主键 |
| `collected_at`、`updated_at` | 东八区 ISO 时间戳 |
| `report_date`、`source` | 业务日和数据来源，联合唯一 |
| `payment_amount`、`overview_cost`、`overview_direct_transaction_amount` | 两位小数的规范化金额文本 |
| `data_json` | 可扩展的原始数据与辅助字段 |
| `schema_version` | 当前为 `1`，字段扩展时递增 |

## 修改边界

影刀源文件位于：

`C:\Users\<用户名>\AppData\Local\ShadowBot\users\<用户ID>\apps\b4c5f56f-274c-4e30-a24d-771954c104e2\xbot_robot\.dev\main.flow.json`

第 51 步包含自定义 Python。修改页面选择器、导航或字段采集时，保留其 JSON 落盘、金额校验和 SQLite 唯一约束；影刀重新编译后应确认生成的 `main.py` 也包含同一段逻辑。成功不能仅看影刀日志，必须同时检查本次 JSON 文件和 `TM.db` 中对应业务日记录。
