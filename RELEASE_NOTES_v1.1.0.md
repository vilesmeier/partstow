# PartStow v1.1.0 — Intelligence & Connectivity（已提交并推送；未打 tag/发布）

> 本文件对应 1.1.0 提交（已按用户授权提交并推送）。**未创建 tag，未发布镜像/Release。** 真实 AI Provider/DigiKey 凭据、Docker 实机、真实 Authelia/目标 MCP 客户端兼容性、独立安全审计等仍未验证；不要把本开发树的自动化测试等同于正式发布。

## 重点

- **MCP Server**：官方 Python SDK Streamable HTTP，只读 17 个 Tools、5 个 Resources 模板、5 个科研 Prompts；现有 API Token 自定义 Bearer、Scope/RBAC/审计、限流/并发/请求体限制；默认关闭、管理员启停；无写入工具。
- **Webhook**：订阅/过滤/签名/测试投递；事务型 Outbox；异步 Worker、有限指数退避、手工重发、历史、重启恢复；物料/库存/低库存阈值/BOM/采购事件；SSRF 防护与受控内网白名单；签名密钥加密、仅显示一次。
- **AI 智能建档**：可选 OpenAI-compatible Provider；外部结构化候选优先，本地/候选字段差异、重复提示、参数映射、人工确认、AI 来源追溯。
- **Datasheet 解析与审核**：pypdf 本地文本层提取；AI 候选带页码/证据、min/typ/max、条件、资格、变体冲突；人工编辑/确认/拒绝后事务应用；OCR/视觉未实现并明确降级。
- **自然语言搜索**：受控结构条件，真实业务服务执行；单位规范化；拒绝任意 SQL/未知字段；Token 目标 Scope。
- **器件比较**：确定性参数/单位/库存/测试条件/目标条件比较，不依赖 AI；可选 AI 摘要仅基于计算结果。
- **系统管理 UI**：AI 配置、MCP、Webhook 标签；物料 AI 候选与 Datasheet 审核；AI 搜索与器件比较页面。
- **迁移与依赖**：新 head `d5f8a2c9e1b7`；`mcp==1.30.0`、`pypdf==7.4.1`；v1.0.0 数据保留。

## 升级摘要

1. 停止写入并备份；记录 v1.0.0 schema `b1e4f7a9c2d3`。
2. 使用 1.1.0 软件/镜像启动（入口自动迁移），或手动 `alembic upgrade head`，目标 `d5f8a2c9e1b7`。
3. 新增模块默认关闭/无需配置；AI 凭据仅在服务端配置；MCP/Webhook 由管理员按需启用。
4. 不要用 1.1.0 软件直接恢复 1.0.0 备份；旧备份应先用对应版本恢复再升级。
5. 更换 `PARTSTOW_SECRET_KEY` 会使既有 Webhook 加密密钥失效，需要重新设置/轮换订阅密钥。

## 验证与未验证项

- 后端 SQLite：165 passed、5 skipped；PostgreSQL：169 passed、1 skipped；前端 57 个 Vitest 通过、类型检查/构建通过；官方 MCP Python SDK 客户端真实 HTTP 流程通过；Ruff、pip-audit（无已知漏洞）与 MkDocs 严格构建通过。证据见 [V1.1.0 验收报告](docs/acceptance-v1.1.0.md)。
- 已验证：SQLite/PostgreSQL 迁移、官方 MCP 客户端、前端构建/测试、依赖审计及 v1.1.0 隔离备份恢复演练（SQLite/PostgreSQL 各 19 项检查；AI/Webhook 新表为空）。未验证：真实 AI Provider/DigiKey、Docker、真实 Authelia/目标 MCP 客户端、真实 Webhook 接收端、独立安全审计、生产主机恢复演练、新页面完整 E2E/360px。
- 许可证仍未确定。

完整范围、验收矩阵、升级方法、风险和待办见 [V1.1.0 验收报告](docs/acceptance-v1.1.0.md) 与 [V1.1.0 实现状态](docs/implementation-status-v1.1.0.md)。
