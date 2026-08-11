# 自动化采集

## 某电商平台供应链报表

生产每日管线只使用影刀应用“某电商平台供应链报表下载”。`crawlers/jd_supply_chain_download.py` 不属于生产或恢复路径，不得由定时任务或无人值守 Agent 调用。

1. 进入供应链报表页，确认“下载数据”控件；未登录时等待人工登录，默认最多 300 秒。
2. 选择“默认横版”并提交导出。
3. 进入“我的报表”，每 10 秒轮询，最多约 20 分钟。
4. 下载列表第一行生成的文件到 `data/raw/JD/`，然后把完整工作簿入 `JD.db`。

关键页面 URL 和选择器是外部契约。网站变更后，先记录当前 URL、可见文本和失败截图，再更新采集代码及本文档。不要改用屏幕坐标。

## 某广告平台 cost/ROI

生产采集使用影刀应用“某广告平台cost与ROI获取”。它在 `https://jzt.jd.com/home/#/index` 选择昨天、读取三个页面指标并落盘 `data/raw/JD/jzt_cost_roi_capture_YYYYMMDD_HHMMSS.json`。Flask 只读取本次任务开始后生成的时间戳 JSON，校验字段、来源、时区和金额后才按业务日期唯一入 `JD.db`。`crawlers/jzt_cost_roi.py` 仅提供金额解析、SQLite 写入和日报公式逻辑；其 Playwright 浏览器入口不属于生产或恢复路径。

- 总花费；
- 快车的“总订单金额”；
- 全站营销的“全站交易额”。

计算：`total_profit = fast_car_order_amount + all_site_transaction_amount`，`ROI = total_profit / total_cost`。页面异步刷新时必须等待稳定的可见 `.show-self` 指标节点，不能读取隐藏或过渡态数字。

同一业务日已有 SQLite 记录时，Flask 仍会运行影刀并比较新 JSON。金额一致复用记录；金额变化时仅用本次已校验的时间戳 JSON 显式更新唯一记录，并在 `data_json` 记录被替换记录 ID 和采集时间。历史 JSON 文件不会删除。

## 影刀

### 人工维护与交付边界

“某广告平台cost与ROI获取”工作流可直接在影刀编辑器中由人工维护，不要求依赖 Agent 或 Codex 修改。工作流负责等待页面、点击“昨天”并将采集结果以时间戳 JSON 落盘到 `data/raw/JD/`；Flask 只负责发现、校验和入库该 JSON。保存工作流后如需调整元素或等待时间，应以影刀编辑器中的当前版本为准。

`ShadowBot_script/` 保存可导入的影刀项目，主要用于人工执行、对照或影刀接口兼容。Flask 只提供单工序执行器：`/api/jd/download`、`/api/jzt/shadowbot-cost-roi`、`/api/jd/auto-report` 和 `/api/jd/report-screenshot`。运行影刀前需要客户端已登录；成功不能只以任务状态判断，还必须确认目标目录出现本次新增文件。

对于某电商平台品仓明细，影刀应用“某电商平台超市品仓明细下载”的第 33 步任意 Python 代码片段直接完成下载、自定义日期文件名和 `data/raw/TM/` 最终落盘；不再经由 `temp` 目录或由 Flask 移动/改名。服务层只校验并消费最终文件。

## 登录态与诊断

- 专用 Chrome 档案是敏感动态数据，Git 已忽略。不得复制到文档、提交或以 SYSTEM 用户运行。
- 自动化默认 `headless=False`，便于登录和诊断。无头模式不能解决首次/过期登录。
- 失败时优先保存页面截图、URL 和错误文本到 `data/logs/`；不要自动重复提交导出，以免生成重复任务或文件。

## 日报截图

`crawlers/jd_dingtalk_report_delivery.py` 使用 WPS 表格 COM 重算并保存正式日报，然后仅在临时副本中处理截图。它保留 L 列首个非空单元格之前的表头；其后的数据行仅保留 L 列值为“上柜”的行，最后精准导出 `A:L` 为 PNG。正式日报不会被隐藏行逻辑修改，临时副本会在导出后删除。

本机旧版 Excel 不支持日报中的 `XLOOKUP`，因此截图必须使用 `ket.Application`（WPS 表格 COM），不允许回退到 `Excel.Application`。接口可选参数 `sheet` 默认为 `报表`；没有 WPS 或正式日报被其他程序占用时，截图工序会明确失败。
