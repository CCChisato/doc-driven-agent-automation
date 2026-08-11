# 钉钉交付

## 当前状态

钉钉能力已保留，但**不属于每日 `daily-report` 管线**。日报是否成功只以本地正式 xlsx 落盘判定。重新接入自动发送前，必须单独进行真实群、权限、文件大小和失败重试验收，并同步更新本文件、架构、运行手册和每日管线文档。

## 两种实现

| 能力 | 入口 | 前提与边界 |
| --- | --- | --- |
| 开放 API 文件发送 | `dingtalk.py`、`POST /api/dingtalk/upload` | 企业内部应用凭证、群会话 ID、机器人入群；支持 `oapi` 与 `robot` 模式 |
| 桌面端发送日报截图 | `crawlers/jd_dingtalk_report_delivery.py`、`POST /api/jd/report-dingtalk-desktop` | 已登录、未锁定的 Windows 钉钉桌面端；发送的是渲染图片而非 xlsx |

开放 API 接口接受本地文件路径或 HTTP(S) URL。URL 会先下载到临时文件；发送大文件前需确认目标钉钉 API 的实时限制与权限。

## 配置

配置只放入未跟踪的 `env.local.bat` 或进程环境：

| 变量 | 用途 |
| --- | --- |
| `DINGTALK_APP_KEY`、`DINGTALK_APP_SECRET` | 内部应用凭证 |
| `DINGTALK_CONVERSATION_ID` | 默认群的 chatid 或 openConversationId |
| `DINGTALK_MODE` | `oapi`（默认）或 `robot` |
| `DINGTALK_ROBOT_CODE` | `robot` 模式的机器人标识 |
| `DINGTALK_GROUPS` | 可选 JSON 群名到会话 ID 映射 |

不将任何真实值写进仓库、日志、截图或文档。调用失败时保留钉钉错误码，但对外展示/提交前清理令牌、群 ID 和 URL 中的敏感参数。

## 发送安全

- 发送行为具外部副作用。没有明确授权时，只测试到文件定位、截图或构造请求，不实际发送。
- 调用方遇到网络失败不能盲目重试；先确认消息是否已送达，避免重复群消息。
- 若转为每日自动步骤，必须为失败制定可观察、可恢复且不重复发送的状态方案；当前内存任务状态不足以单独保证幂等发送。
