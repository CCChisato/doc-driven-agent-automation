# 系统架构

## 分层

```mermaid
flowchart LR
    L["start_unattended.bat"] --> M["Rust MCP :8800"]
    M -->|"health/HTTP"| F["Flask 执行层 :8799"]
    M -->|"cron 08:40"| D["daily-report 组合服务"]
    D --> F
    F --> C["影刀 RPA 采集器"]
    F --> B["日报制表器"]
    F --> J["某广告平台采集器"]
    F --> S["日报截图/钉钉桌面端"]
    C --> R["data/raw/JD/*.xlsx"]
    C --> DB["data/raw/JD.db"]
    B --> O["data/reports/JD/*.xlsx"]
    J --> DB
    J --> O
    S --> P["screenshots/*.png"]
```

## 运行职责

| 层 | 组件 | 责任 | 不应承担的责任 |
| --- | --- | --- | --- |
| 启动层 | `start_unattended.bat` | 构建 MCP、加载本地环境变量、进程退出后重启 | 修改系统级电源策略、管理登录态 |
| 控制层 | `mcp-server/` | 暴露 MCP 工具、维护内存任务表、守护 Flask、编排每日任务 | 直接操作 Excel 或浏览器 |
| 执行层 | `server.py` | 将业务函数封装为本地 HTTP 接口 | 保存业务调度状态 |
| 领域层 | `crawlers/`、`JD_report/` | 下载、入库、制表、截图与发送 | 决定 cron 时间或跨层 HTTP 路由 |
| 数据层 | `data/` | 保存原始文件、SQLite、日报、日志和截图 | 存储凭证或由 Git 追踪的配置 |

## 每日某电商平台日报

`daily-report` 由 Rust 调度器在 `0 40 8 * * *`（六段 cron，本地时区）运行：

1. 调 `jd-download`，运行影刀默认横版应用；只接受本次新增、业务日期为昨天的 xlsx。
2. 调 `jzt-shadowbot-cost-roi`，运行影刀某广告平台应用；只接受本次生成的时间戳 JSON 并写入集中 SQLite。
3. 查找前一天默认横版；缺失即停止。调 `jd-auto-report` 校验两个源文件、写入某广告平台快照并生成正式日报。
4. 调 `jd-report-screenshot` 渲染“报表”工作表；截图失败即使日报文件已落盘也标记整条任务失败。

日报的业务日期由下载文件名决定，通常是运行日的前一天。

## 设计约束

- MCP 任务表只存在内存；重启后恢复代码中的默认任务，动态创建的任务不会持久化。
- Flask 与 MCP 都是本机环回地址服务，不应暴露到公网。
- 每日某电商平台链路不使用 Playwright/Chrome 爬虫；登录态与页面操作由当前 Windows 用户的影刀客户端承担。
- Excel 通过 ZIP/XML 精确修改，避免 `openpyxl` 重写时丢失模板媒体和扩展内容。
- 影刀下载和影刀某广告平台采集是当前 `daily-report` 的必需前置步骤；钉钉上传不在链路中。
