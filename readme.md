# 文档驱动的 AI Native 开发范式

> **一个人 + 多个 AI Agent，三天交付一个生产级电商数据自动化系统。**
> 本仓库是这套实践的可运行参考实现（已脱敏），同时是一份 **CodeBase 级 Skill**：
> 它演示了「Flask 胶水层 + Axum 业务层 + 文档同步 + Multica 多 Agent 协作 + Codex/Skill/MCP + 定时任务与 Agent 监督 Fallback」的完整开发范式，
> 可作为任何「高速迭代、单人可维护、AI 可接手」系统的架构蓝图。

---

## 一、这个故事讲了什么

2026 年 8 月，作者在没有任何专业产品/后端/测试支持、且只有极短交付窗口的条件下，
从零构建了一个每天 08:40 自动生成**上一业务日电商数据日报**的生产系统，并完整交付：

- **采集**：影刀 RPA 登录第三方后台，下载/读取报表与广告投放数据；
- **入库**：原始数据按 SHA-256 幂等写入 SQLite，广告投放数据按 `(业务日, 来源)` 唯一约束落库；
- **制表**：以 ZIP/XML 精确修改 Excel 模板（保留公式、图片、样式），生成正式日报；
- **截图**：桌面表格程序重算并导出「报表」页 PNG；
- **交付**：影刀桌面端把最新截图发送到企业数据群；
- **调度与守护**：Rust 常驻服务按 cron 触发，失败按单工序边界恢复；
- **可维护性**：完整文档体系、故障恢复手册、交接材料、Agent 协作规则。

三天的约束没有让系统沦为「一次性脚本」：它可继续迭代、可重构、可交接，
是**文档 + 领域分界的快速迭代方式**下长出来的产物，而不是「AI Slop」。

<img width="785" height="675" alt="image" src="https://github.com/user-attachments/assets/23ffce25-1770-4b07-bc0c-f10da3a03691" />
<img width="870" height="668" alt="image" src="https://github.com/user-attachments/assets/b051656d-b7b1-4c35-ad2a-bc847d139677" />

---

## 二、系统架构：为什么是「Flask 胶水层 + Axum 业务层」

```mermaid
flowchart LR
    L["start_unattended.bat"] --> M["Rust/Axum MCP 控制层 :8800"]
    M -->|"health/HTTP"| F["Flask 执行层 :8799"]
    M -->|"cron 08:40"| D["daily-report 组合服务"]
    D --> F
    F --> C["影刀 RPA 采集器"]
    F --> B["日报制表器"]
    F --> J["某广告平台采集器"]
    F --> S["日报截图 / 钉钉桌面端"]
    C --> R["data/raw/JD/*.xlsx"]
    C --> DB["data/raw/JD.db"]
    B --> O["data/reports/JD/*.xlsx"]
    J --> DB
    J --> O
    S --> P["screenshots/*.png"]
```

| 层 | 组件 | 责任 | 不应承担的责任 |
| --- | --- | --- | --- |
| 启动层 | `start_unattended.bat` | 构建 MCP、加载本地环境变量、进程退出后重启 | 修改系统电源策略、管理登录态 |
| 控制层 | `mcp-server/`（Rust/Axum） | 暴露 MCP 工具、内存任务表、守护 Flask、编排每日任务 | 直接操作 Excel 或浏览器 |
| 执行层 | `server.py`（Flask） | 把每个业务动作封装为本地 HTTP 接口（胶水层） | 保存业务调度状态 |
| 领域层 | `crawlers/`、`JD_report/` | 下载、入库、制表、截图与发送 | 决定 cron 时间或跨层路由 |
| 数据层 | `data/` | 原始文件、SQLite、日报、日志和截图 | 存储凭证或由 Git 追踪的配置 |

**这套分层的核心思想**：

1. **Flask 是胶水层，不是业务层**。每个业务函数被封装成一个「一个动作、一个接口」的原子服务
   （下载、入库、制表、截图、发送各自独立）。这让 AI Agent 可以精确调用、精确测试、精确重跑，
   而不会把整条链路变成黑盒。
2. **Rust/Axum 是控制面**。调度、守护、编排、健康检查放在常驻的 Rust 服务里，
   用 MCP（Model Context Protocol）把工具暴露给 Agent，让 Agent 能「看状态、跑服务、查任务」。
3. **领域分界**：页面操作交给 RPA（影刀），编排交给 Rust，胶水交给 Flask，数据交给 SQLite/Excel。
   每一层都不知道其他层的实现细节，因此任何一层都可以被替换或由 Agent 单独修复。

---

## 三、核心范式

### 1. 文档驱动开发：文档就是接口契约

- `README.md` 只做入口与硬性协作约束；**`document/` 是唯一详细文档库**；
- 代码行为、输入输出或配置改变时，**必须同步更新对应主题文档**（见 `document/agent-guide.md`），
  没有完成文档同步的变更视为未完成；
- 文档不是「事后注释」，而是 **Agent 的 prompt 与接口契约**：
  架构、API 参考、数据契约、运行手册、故障恢复、登录策略全部可被 Agent 读取并执行。

### 2. Multica 多 Agent 协作

- 通过 Multica 工作区把任务分派给多个 Agent（云端 Agent、本机 Codex 运行时、NAS 上的智能体）；
- 每个 Agent 有明确的执行位置与职责边界；工单、评论、附件构成协作闭环；
- 本仓库保留了一套「把报表系统接入多 Agent 工作区」的完整配置与操作文档作为参考。

### 3. Codex + Skill + MCP

- **Codex** 作为编码 Agent：读文档、改代码、跑测试、同步文档；
- **Skill** 沉淀领域知识：本仓库本身就是一份 CodeBase 级 Skill（根目录 `SKILL.md`），
  任何 Agent 克隆本仓库后都能快速理解并复用这套范式；
- **MCP** 把本机服务变成 Agent 可调用的工具：`runtime_info`、`run_service`、`list_scheduled_tasks`、
  `create_scheduled_task` 等，让 Agent 不只是「写代码」，还能「操作生产系统」。

### 4. 定时任务 + Agent 监督的 Fallback

- Rust 内存调度器按六段 cron 触发 `daily-report`，每 20 秒扫描一次；
- **每一步都有单工序边界**：失败只重跑该工序（下载失败只重跑下载、截图失败只重跑截图），
  绝不盲目整链重跑，避免重复下载、重复发送或覆盖有效数据；
- **Agent 监督**：健康检查端点 + 结构化日志 + 故障恢复手册，
  让 Agent 能定位「最后一个失败工序」并执行最小副作用恢复；
- 数据缺失时**宁可明确失败**，也不以空数据伪造成功——这是生产系统与 demo 的分水岭。

---

## 四、我做了哪些工作

| 领域 | 产物 | 说明 |
| --- | --- | --- |
| RPA 采集 | `ShadowBot_script/` | 可导入的影刀项目、选择器、流程转换脚本（公开工作流保留脚本与操作顺序） |
| 浏览器参考实现 | `crawlers/` | Playwright 下载、原始数据入库、桌面截图与钉钉发送参考模块 |
| 报表工程 | `JD_report/build_report.py` | 以 ZIP/XML 精确写入「源数据」页，保留模板公式/图片/样式 |
| 数据契约 | SQLite 表 + `document/data-contracts.md` | SHA-256 幂等入库、`(业务日,来源)` 唯一约束、金额文本精度 |
| 执行层 | `server.py` | 约 20 个原子 HTTP 服务：制表、下载、采集、截图、发送、批量回补 |
| 控制层 | `mcp-server/`（Rust） | Axum MCP 服务、服务注册表、Flask 守护、cron 调度、内存任务表 |
| 启动器 | `start_unattended.bat` | 构建 Rust、加载本地环境变量、崩溃重启、日志镜像 |
| 文档体系 | `document/*.md` | 架构、API、数据、自动化、运行、故障恢复、登录与技术债、Agent 协作规则 |
| 交接材料 | 运行手册、Codex 交接说明、工作留档 | 让「一个人维护」变成「任何 Agent 可接手」 |

---

## 五、这个时代如何最大化 AI 开发杠杆

作者用三天交付完整结果的真正原因，不是「AI 写得快」，而是**重新设计了人机协作的接口**：

1. **让文档成为 prompt**。与其每次给 Agent 长篇大论，不如把知识沉淀成文档/Skill，
   Agent 自己会去读。文档同步规则（`agent-guide.md`）保证代码与文档永远一致，
   于是 Agent 读到的永远是最新的契约。
2. **把系统切成 Agent 可编排的原子服务**。本地 HTTP 接口 + MCP 工具 = Agent 的「手」。
   系统越小粒度、越无状态，Agent 越能精确干预、测试与恢复。
3. **用 Skill 沉淀可复用知识**，而不是每次重写提示词。一次调试的结论、一次踩坑的修复，
   都应该以文档/Skill 的形式留下来，让下一次由任何 Agent 直接复用。
4. **单工序验收 + 失败边界**。每一步都有可验证产物（文件落盘、JSON、截图、SQLite 行），
   失败只重跑该工序。这让「无人值守 + Agent 监督」成为可能。
5. **领域分界**。页面操作交给 RPA，编排交给 Rust，胶水交给 Flask，数据交给 SQLite/Excel，
   人只负责定义边界与验收。每一层都可被独立替换、独立修复、独立测试。
6. **把「可交接」当作验收标准**。系统不是为「跑一次」而写，而是为「任何 Agent/人能接手」而写。

> 这套范式的本质：**用文档和边界把不确定性锁住，把重复劳动交给 Agent，
> 让人专注在「定义什么是正确」上。**

---

## 六、目录结构

| 路径 | 职责 |
| --- | --- |
| `server.py` | Flask 执行层：原子 HTTP 服务（胶水层） |
| `mcp-server/` | Rust/Axum MCP 控制层：编排、定时、守护 |
| `crawlers/` | Playwright 参考实现、数据存储、桌面交付 |
| `JD_report/` | 日报模板与制表逻辑 |
| `ShadowBot_script/` | 影刀可导入项目与转换脚本 |
| `data/` | SQLite（已清空数据，仅保留表结构）、运行时目录 |
| `document/` | 唯一详细文档库（事实来源） |
| `TM_report/` | 某电商平台数据源与业务逻辑调查清单 |

---

## 七、快速开始

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium   # 仅参考实现需要
# 启动控制面（构建 Rust MCP + 拉起 Flask）
.\start_unattended.bat
# 健康检查
Invoke-WebRequest http://127.0.0.1:8800/health -UseBasicParsing
Invoke-WebRequest http://127.0.0.1:8799/api/health -UseBasicParsing
```

> 本仓库已脱敏：不含真实业务数据、凭证、Cookie、公司配置或可复用登录态。
> 直接运行需要按 `document/` 中的文档准备本机登录态、RPA 客户端与环境变量。

详细说明请从 **[文档导航](document/project-overview.md)** 开始。

---

## 八、作为 CodeBase 级 Skill 使用

本仓库根目录的 [`SKILL.md`](SKILL.md) 是给 AI Agent 的「如何理解并使用这套范式」的入口。
克隆本仓库后，Agent 可以：

1. 阅读 `SKILL.md` 与 `document/agent-guide.md`，理解分层与协作规则；
2. 以 `document/` 为事实来源，快速定位任一功能的实现与契约；
3. 复用 `server.py` / `mcp-server/` / `document/` 的分层骨架，
   把任何「定时 + 采集 + 制表 + 交付 + 恢复」的业务在几天内跑起来。

---

## 九、开源声明

- 本仓库是脱敏后的**架构参考与指南**，所有真实业务数据、API Key、公司配置均已移除/改写；
- 影刀工作流与页面选择器仅作为公开 RPA 工作流示例保留；
- 本项目与 Teable 开源项目无关，`TeableDB` 仅为历史内部项目名。

## License

MIT
