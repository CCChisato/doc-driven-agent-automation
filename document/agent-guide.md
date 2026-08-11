# Agent 开发指南

本项目把文档视为接口的一部分。任何代码、配置、数据结构、运行链路或自动化选择器的变更，必须在同一提交/交付中更新相应文档；没有完成文档同步的变更视为未完成。

## 强制工作流

1. 阅读根目录 `README.md`、本文件和将要修改模块对应的主题文档。
2. 在改代码前确认变更会影响哪些输入、输出、接口、数据、操作步骤或风险边界。
3. 实现代码与文档更新；不可只在最终回复里描述行为变化。
4. 运行与变更风险相称的验证，并在文档中更新验收命令、已知限制或故障处理。
5. 交付前检查 `git diff --name-only`：只要改动不全是文档，就必须有对应的 `document/*.md` 更新；最终说明列出已更新的文档与未验证项。

## 代码到文档映射

| 改动范围 | 必须同步的文档 |
| --- | --- |
| 根目录结构、模块职责、新组件 | `project-overview.md`、`architecture.md` |
| `start_unattended.bat`、端口、启动、日志、恢复步骤 | `runbook.md`、`architecture.md` |
| `server.py` 路由、请求/响应、服务注册 | `api-reference.md`；若改变业务链还更新 `architecture.md` |
| `mcp-server/` 工具、任务、cron、守护 | `mcp-server.md`、`architecture.md`、`runbook.md` |
| `JD_report/` 模板、工作表、计算、输出 | `jd-report-pipeline.md`、`data-contracts.md` |
| `crawlers/jd_*`、某广告平台、SQLite | `automation.md`、`data-contracts.md`、`jd-report-pipeline.md`（影响日报时） |
| 某电商平台采集或影刀某电商平台项目 | `tmall.md`、`automation.md` |
| `dingtalk.py`、桌面发送、发送策略 | `dingtalk.md`、`api-reference.md` |
| 依赖、环境变量、敏感配置 | `project-overview.md`、`runbook.md`，必要时相关主题文档 |

## 写作规范

- 以当前代码和可复现命令为事实来源；不要保留过期的“计划接入”描述。
- 明确区分“当前已运行”“保留但未接入”“历史资料”。
- 文档不得包含真实密钥、Cookie、群会话 ID、个人账号或可复用登录态路径内容。
- API 文档要写 HTTP 方法、路径、必填字段、可选字段、关键响应和错误条件。
- 数据文档要写文件命名、主键/唯一约束、格式精度和禁止手工修改的原因。
- 修改页面选择器时，记录业务锚点与失败诊断位置；不要记录无意义的屏幕坐标。

## 新功能准入

新增服务、任务或自动化前，至少完成：

1. 在 `server.py`/Rust 服务表中定义稳定名称和输入。
2. 写入对应主题文档及本文件映射。
3. 写明成功判定、超时、重试和失败后不应重复执行的副作用。
4. 对会发送消息、上传文件、写数据库或启动浏览器的能力，写明人工确认点与凭证边界。

## 变更完成检查

```powershell
git diff --check
git diff --name-only
python -m py_compile server.py crawlers\*.py JD_report\*.py
```

Rust 变更额外执行 `cargo build`（在 `mcp-server` 目录）。涉及实际网站、钉钉、Chrome 登录态或生产数据的验证必须保持最小副作用，不能为了“测试通过”重复创建下载、发送或业务记录。
