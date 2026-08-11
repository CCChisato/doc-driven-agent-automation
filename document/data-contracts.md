# 数据契约

## 文件约定

| 数据 | 路径与格式 | 约束 |
| --- | --- | --- |
| 某电商平台默认横版 | `data/raw/JD/*.xlsx` | 文件名必须含 `-YYYYMMDD-`；模板公式依赖的核心列 `A:AX` 表头必须与日报模板“源数据”页完全一致。`AX` 后为当前模板未引用的仓库扩展字段，允许随某电商平台导出增减，但原始表头和值必须原样入库/回写；若导出少列，制表副本只补空单元格保持固定列宽，绝不虚构数值 |
| 正式日报 | `data/reports/JD/日报-YYYYMMDD.xlsx` | 只有精确文件名算正式落盘；测试文件不可替代 |
| 日报截图 | `data/reports/JD/screenshots/*.png` | 由“报表”页渲染，失败不影响日报有效性 |
| 集中数据库 | `data/raw/JD.db` | 新流程唯一可写的业务 SQLite |
| 历史销售库 | `data/history/jd_sales.db` | 历史遗留，只读；新代码不得写入 |

## `JD.db` 业务表

### `jzt_cost_roi_records`

以 `(report_date, source)` 唯一，保证一个来源在一个业务日只保留一条某广告平台快照。

| 字段 | 说明 |
| --- | --- |
| `id` | UUID 主键 |
| `report_date` | `YYYY-MM-DD` 业务日期 |
| `source` | 当前为 `某广告平台-首页` |
| `total_cost`、`fast_car_order_amount`、`all_site_transaction_amount`、`total_profit` | 两位小数的文本，避免二进制浮点误差 |
| `roi` | 四位小数的文本，公式为 `total_profit / total_cost` |
| `data_json` | 可扩展的原始/辅助字段 JSON |
| `collected_at`、`updated_at` | UTC ISO 时间戳 |

影刀快照 JSON 的 `captured_at` 仅表示影刀执行采集的时刻，**不是**页面数据的业务日期。导入时必须将 `captured_at` 的本地日期减一天写入并校验 `assume_date`（格式 `YYYY-MM-DD`）；`report_date` 必须严格等于该 `assume_date`。例如 `captured_at: 2026-08-07T08:45:09+08:00` 的数据业务日为 `assume_date: 2026-08-06`。禁止根据当前系统日期或 JSON 文件名推断业务日期。

调用采集器时若当天记录存在，必须复用该记录，不启动浏览器。影刀页面日期、弹窗或读取值异常时，可调用 `/api/jzt/manual-cost-roi` 人工复核回退：必须提供业务日、三项金额和原因；同日唯一记录会原子替换，`data_json.extra` 留存 `entry_mode=manual_fallback`、输入值、原因以及被替换记录 ID/时间。禁止直接改 SQLite 金额。

### `jd_default_horizontal_rows`

存储每份默认横版的逐行原始单元格 JSON 与来源信息。来源文件 SHA-256 和行号共同保证幂等写入；业务字段包括 `report_date`、`source_row_number`、`sku`、`yesterday_sales` 和 `previous_sales`。正式制表会从这里恢复昨天完整的 5492 列源数据，并从这里读取前日销量；不再在制表时解析 raw xlsx，也不再向旧 `jd_sales.db` 写入。若同一业务日有多份来源，常规恢复选最新入库快照；每日正常链路会锁定刚刚校验入库的 SHA-256 快照。

## Excel 模板契约

日报模板至少有“源数据”“总表 (2)”和“报表”工作表。制表逻辑使用 ZIP/XML 修改以保留图片与公式，修改模板前必须验证这些名称和引用：

| 单元格 | 契约 |
| --- | --- |
| `总表 (2)!P47` | 公式引用隐藏工作表“京准通数据”!`B1` |
| `报表!A4` | 固定为该文件的 `report_date`，不得保留会随重算漂移的 `TODAY()-1` |
| `报表!J4` | 公式引用 `总表 (2)!P47` |
| `报表!K4` | `IFERROR('京准通数据'!B5,0)`，即 ROI |
| `报表!K7:K85` | 按 SKU 填充前一日销量；缺失时留空 |

采集器会在不存在时创建隐藏的“京准通数据”页，并启用完整重算。不要用常规 Excel 库整体另存日报，除非已验证图片、样式、扩展内容和上述公式都保留。
