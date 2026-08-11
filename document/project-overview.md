# 项目概览

## 目标与边界

TeableDB 是 Windows 上运行的电商数据自动化工作区，现阶段的稳定业务目标是：每天本地时间 08:40 生成并落盘上一业务日的某电商平台日报。名称沿用历史项目名；当前仓库没有运行中的 Teable 数据同步脚本。

日报落盘成功的标准是 `data/reports/JD/日报-YYYYMMDD.xlsx` 与对应截图均存在且有效。每日定时任务在此基础上还会通过影刀桌面端发送最新截图到“某企业数据群”；发送失败不会删除已落盘日报和截图，但该次定时任务会标记为失败。

## 目录职责

| 路径 | 职责 | 运行产物/注意事项 |
| --- | --- | --- |
| `server.py` | Flask 执行层 HTTP 入口 | 仅监听 `127.0.0.1:8799` |
| `start_unattended.bat` | 常驻启动器 | 构建并重启 Rust MCP 服务 |
| `crawlers/` | 可复用 Playwright、数据存储和桌面交付模块 | 登录态、页面选择器均属外部依赖 |
| `JD_report/` | 日报模板与制表逻辑 | 模板包含公式、图片和固定工作表名 |
| `mcp-server/` | Rust/Axum MCP 控制层、Flask 守护和 cron 调度 | 监听 `127.0.0.1:8800` |
| `ShadowBot_script/` | 影刀可导入项目及转换辅助脚本 | 供人工/兼容性使用，不是每日管线入口 |
| `data/raw/JD/` | 某电商平台供应链原始 xlsx | 文件名必须包含 `-YYYYMMDD-` |
| `data/raw/JD.db` | 集中原始数据与某广告平台快照库 | 业务数据，禁止手工修改金额 |
| `data/reports/JD/` | 正式日报和截图 | 带“测试”字样的文件不算正式日报 |
| `data/logs/` | 启动器、MCP、Flask 和自动化诊断日志 | 可用于排障，不提交 |
| `document/` | 唯一详细文档目录 | 本文件体系的事实来源 |

## 快速开始

1. 安装 Python 依赖：`python -m pip install -r requirements.txt`。
2. 安装 Playwright 浏览器依赖：`python -m playwright install chromium`（仅首次或环境重建时）。
3. 准备当前 Windows 用户可用的 Chrome 自动化登录态：`data/chrome_profiles/jd_automation`。该目录含敏感信息，已被忽略。
4. 执行 `start_unattended.bat`，再访问 `http://127.0.0.1:8800/health` 和 `http://127.0.0.1:8799/api/health`。

完整部署、巡检与恢复过程见 [运行手册](runbook.md)。

## 文档导航原则

- 代码行为、输入输出或配置改变时，修改对应主题文档，而不是在本文件复制细节。
- `README.md` 是项目入口、分享性范式说明与硬性协作约束；详细接口/数据/运行契约仍只放在 `document/`。
- 新模块必须在本文件的目录职责表和 [Agent 开发指南](agent-guide.md) 的文档映射中登记。
