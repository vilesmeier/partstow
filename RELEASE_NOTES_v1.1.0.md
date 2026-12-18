# PartStow v1.1.0 — Intelligence & Connectivity Release Notes

| 属性 | 内容 |
|---|---|
| 版本 | `1.1.0` |
| 功能提交 | `5863e46`（`feat(release): implement PartStow v1.1.0 intelligence and connectivity`） |
| 基线 | tag `v1.0.0`（commit `cf10baf`） |
| 数据库迁移 | `b1e4f7a9c2d3` → `d5f8a2c9e1b7` |
| 日期 | 2026-12-18 |
| 提交/推送状态 | 已提交并推送 |
| Tag / 发布状态 | **已创建并推送 tag `v1.1.0`；未发布 Docker 镜像或 Release 产物** |

> 本发布说明对应已提交的 1.1.0 代码与文档。真实 AI Provider/DigiKey 凭据、Docker 实机、真实 Authelia 与目标 MCP 客户端兼容性、独立安全审计等仍未验证；自动化测试通过不等同于正式生产发布验收。

## 1. 版本亮点

- **MCP Server**：基于官方 Python SDK `mcp==1.30.0` 的 Streamable HTTP 服务端点 `/mcp`；17 个只读 Tools、5 个 Resources 模板、5 个科研工作流 Prompts；使用现有 API Token 的自定义 Bearer + Scope/RBAC/审计；每次 Tool/Resource 调用重新校验当前权限；默认关闭、管理员可启停；不提供写入工具、任意 SQL、文件或命令访问。
- **Webhook**：系统管理订阅、事件/过滤/密钥/超时/重试/测试投递；事务型 Outbox；异步 Worker、有限指数退避、手工重发、投递历史、重启恢复；支持物料、库存/低库存阈值、BOM 发布与采购生命周期事件；HMAC-SHA256 签名、加密密钥、SSRF 防护与受控内网白名单。
- **AI 智能建档**：可选 OpenAI-compatible Provider；服务端凭据、连接测试、任务模型路由、全局关闭、Token 用量/任务状态；外部结构化候选优先，本地/候选字段差异、重复提示、参数映射、人工确认与 AI 来源追溯。
- **Datasheet 解析与审核**：pypdf 本地 PDF 文本层提取；AI 候选带页码/证据、min/typ/max、条件、资格、变体冲突；逐项编辑/确认/拒绝后事务应用；未映射、未知单位、缺证据、变体冲突不静默写入；OCR/视觉未启用并明确降级。
- **自然语言搜索**：AI 将查询转为受控结构化条件，由现有物料/项目/BOM 缺料/采购/物料使用服务执行真实查询；单位规范化（如 mΩ）；拒绝未知/歧义字段、任意 SQL 与未授权目标；Token 目标 Scope 检查。
- **器件比较**：确定性参数/单位/库存/测试条件/目标条件比较，不依赖 AI；缺失值与测试条件差异明确标注；可选 AI 摘要仅基于计算结果。
- **前端**：系统管理 AI/MCP/Webhook 页面、物料智能建档候选与 Datasheet 审核面板、独立 AI 搜索与器件比较页面。
- **迁移与依赖**：新增迁移 `d5f8a2c9e1b7`；新增 `mcp==1.30.0`、`pypdf==7.4.1`；保留 v1.0.0 用户、权限、物料、库存、BOM、采购、附件、API Token 与外部来源数据。

## 2. 功能验收摘要

| 功能 | 状态 |
|---|---|
| MCP-01～04 | 开发树实现并通过；官方 MCP Python SDK 客户端真实 HTTP 端到端通过；真实 Authelia/商业客户端兼容性与完整 OAuth 未验证 |
| WH-01～03 | 开发树实现并通过；签名、重试、手工重发、重启恢复、SSRF、事件与低库存阈值测试通过；真实接收端未联调 |
| AI-01/02/04/07 | 适配器、结构化契约、故障降级、PDF 文本提取、比较摘要实现并通过受控契约测试；**真实 AI Provider/模型质量与真实供应商聚合未验证** |
| AI-03/05/06 | 智能建档候选/来源追溯、Datasheet 审核应用、自然语言受控查询与单位规范化通过本地自动化测试 |
| UI-09 | 已实现；TypeScript 检查、生产构建、57 个 Vitest 通过；新增页面浏览器 E2E 未执行 |
| QA-04 | 部分通过：SQLite/PostgreSQL 回归与迁移、官方 MCP 客户端、备份恢复、依赖审计、文档通过；外部凭据/Docker/Authelia/目标客户端/独立安全审计门禁未关闭 |

## 3. 验证结果

| 检查 | 结果 |
|---|---|
| 后端 SQLite | **165 passed, 5 skipped** |
| 后端 PostgreSQL | **169 passed, 1 skipped** |
| 前端 | **57 tests passed**；类型检查、生产构建通过 |
| 官方 MCP Python SDK 客户端 | 真实 uvicorn + 官方 Streamable HTTP 客户端端到端通过 |
| v1.0.0 非空库升级/回退 | SQLite 与 PostgreSQL 均通过（`b1e4f7a9c2d3` → `d5f8a2c9e1b7`） |
| 备份恢复演练 | SQLite、PostgreSQL 各 19/19 检查通过（AI/Webhook 新表为空计数核对） |
| 静态检查 | Ruff 检查与格式检查通过 |
| 依赖审计 | Python `pip-audit -r requirements.lock` 无已知漏洞；前端生产依赖审计 0 vulnerabilities |
| 文档 | MkDocs 严格构建通过 |

详细证据、测试矩阵、外部门禁与 360px/E2E 说明见 [V1.1.0 验收报告](docs/acceptance-v1.1.0.md) 与 [V1.1.0 实现状态](docs/implementation-status-v1.1.0.md)。

## 4. 从 v1.0.0 升级

1. 停止写入并用 v1.0.0 软件生成、校验备份；记录当前 schema `b1e4f7a9c2d3`。不要用 v1.1.0 软件直接恢复 v1.0.0 归档。
2. 部署 1.1.0 代码/镜像（入口自动迁移），或手动执行 `alembic upgrade head`；目标迁移为 `d5f8a2c9e1b7`，`down_revision=b1e4f7a9c2d3`。
3. AI/MCP/Webhook 均为可选模块：AI 默认关闭且凭据只在服务端配置；MCP 默认关闭、管理员按需启用；Webhook 无订阅时不产生投递。新增变量见 [配置参考](docs/configuration.md) 与 `.env.example`。
4. 启动后验证健康检查、登录、物料/库存/项目/采购核心流程与原有数据可访问；再验证 AI 连接测试（需凭据）、MCP 只读调用与 Webhook 测试投递。
5. 回退时停止写入，使用升级前备份与 v1.0.0 软件恢复；生产回退不要依赖跨版本直接恢复。
6. 更换 `PARTSTOW_SECRET_KEY` 会使现有 Webhook 签名密钥无法解密，需要管理员重新设置或轮换相关订阅密钥。

## 5. 已知限制与未验证项

- **真实 AI Provider 未验证**：当前环境无合法授权凭据/模型服务；AI 仅完成适配器、Schema、受控 HTTP 契约、故障/安全边界与合成 PDF 测试，真实模型输出质量、供应商条款与真实提示注入对抗未验收。
- **OCR/视觉未实现**：仅支持文本层 PDF；扫描件返回明确降级错误。
- **MCP 不是完整 OAuth 服务**：使用自定义 Bearer API Token；仅验证官方 MCP Python SDK 客户端，真实 Authelia/商业客户端兼容性待目标环境验证。Tools 列表对有效 Token 可见，调用时按 Scope 拒绝。
- **Webhook 真实接收端未验证**：真实 ntfy/外部接收端、生产出站网络与超时未联调；至少一次投递要求接收端按 `event_id` 去重；DNS rebinding 检查与连接之间仍有残余窗口，需网络策略兜底。
- **Docker/反代/Authelia**：当前环境 Docker 守护进程不可用；镜像构建、空库启动、v1.0.0 数据卷升级、健康检查、反向代理/HTTPS 与镜像扫描未实测。
- **独立安全审计/渗透测试**未执行。
- **新页面浏览器 E2E/360px**：已添加 `frontend/e2e/v1_1.spec.ts`，但当前环境未能安装 Playwright Chromium，未实际执行；v1.0 E2E 历史基线保留。
- **MCP 工具覆盖**：17 个工具均注册并做统一授权/列表检查，但自动化客户端只实际调用部分读取工具；其余工具复用现有业务服务。
- **许可证**尚未确定；tag `v1.1.0` 已创建并推送，镜像/Release 未发布。

## 6. 相关文档

- [V1.1.0 需求增补](docs/PartStow-v1.1.0-Requirements.md)
- [V1.1.0 验收报告](docs/acceptance-v1.1.0.md)
- [V1.1.0 实现状态](docs/implementation-status-v1.1.0.md)
- [V1.1.0 实施计划](docs/superpowers/plans/2026-12-18-v1.1.0-intelligence-connectivity.md)
- [API 文档](docs/api.md)、[安全](docs/security.md)、[配置](docs/configuration.md)、[部署与升级](docs/deployment.md)、[用户指南](docs/user-guide.md)、[备份](docs/backup.md)
- [ADR-0006：AI 能力](docs/decisions/ADR-0006-ai-intelligence.md)、[ADR-0007：MCP 与 Webhook](docs/decisions/ADR-0007-mcp-and-webhooks.md)
