# PartStow V1.1.0 实现状态

日期：2026-12-18　基线：`v1.0.0`（commit `cf10baf`）　开发树版本：`1.1.0`　状态：已按用户授权提交并推送并创建/推送 tag `v1.1.0`；未发布镜像/Release

范围依据 [V1.1.0 需求](PartStow-v1.1.0-Requirements.md)。完整验收证据、升级步骤与已知限制见 [V1.1.0 验收报告](acceptance-v1.1.0.md)。

## 1. 已实现内容

### MCP（MCP-01～04）

- 官方 Python SDK `mcp==1.30.0`，FastMCP/Streamable HTTP，独立 `/mcp`（也接受 `/mcp/`）端点；默认关闭，管理员可运行时启停。
- 自定义 Bearer API Token 鉴权，复用用户、RBAC、Scope、审计；不宣称完整标准 OAuth。每次 Tool/Resource 调用重新校验 Token、用户 active、当前角色权限与 Scope；Token 撤销/用户禁用下一次调用失效。
- 17 个只读 Tools：`search_parts`、`get_part`、`get_part_parameters`、`compare_parts`、`get_alternative_parts`、`get_datasheet_links`、`get_stock`、`get_stock_locations`、`get_low_stock_parts`、`list_projects`、`get_project`、`list_boms`、`get_bom`、`analyze_shortage`、`list_purchase_orders`、`get_incoming_stock`、`get_part_usage`。
- 5 个 Resources 模板：parts、parts/parameters、parts/stock、projects、boms/versions；5 个科研 Prompts。Resources 与 Tools 共用权限/审计包装；Prompts 无业务数据/凭据。
- 请求体、并发、每分钟频率、分页上限；Host/DNS rebinding 校验；审计 `mcp.tool_call`/`mcp.resource_read`。管理员状态/开关接口仅会话 Admin，Token 禁止。
- 官方 MCP Python SDK 客户端真实 HTTP 端到端测试通过（uvicorn + `ClientSession`）。

### Webhook（WH-01～03）

- 系统管理 Webhook 订阅 CRUD、启停、事件选择、分类/制造商/物料/项目过滤、超时/最大尝试次数/初始退避、测试投递、密钥轮换、删除。
- 事务型 Outbox：业务事务内写事件与匹配订阅的待投递记录；回滚不产生有效事件；外部接收端失败不进入业务事务。
- 事件：material.created/updated、inventory.received/issued、inventory.low_stock/stock_recovered（低库存/恢复仅在状态阈值变化时触发）、bom.published、purchase.ordered/received/closed。
- 异步 Worker：条件认领/Lease、有限指数退避、临时/永久错误区分、投递历史、手工重发、应用重启后过期锁/待处理恢复；至少一次语义。
- HMAC-SHA256 签名/时间戳；签名密钥用 `PARTSTOW_SECRET_KEY` 派生 Fernet 密钥加密存储，仅创建/轮换一次显示；SSRF 协议/端口/地址/重定向防护与显式内网主机白名单。
- 后续迁移 `d5f8a2c9e1b7` 新增 Webhook 表/索引；保留期清理可配置。

### AI、Datasheet、自然语言查询与比较（AI-01～07）

- OpenAI-compatible Chat Completions 适配器（超时/重试/并发/Token 用量）；服务端 API Base/Key/模型环境或受保护文件，连接测试、任务模型路由、全局启停；`ai_jobs` 任务状态/失败原因/用量；`/ai/info` 向登录用户显示可用状态与管理员数据处理策略。
- 智能建档候选：外部结构化供应商候选优先（未配置/失败降级）、本地/外部候选、分类/字段/参数/重复/来源/差异；人工选择填入表单；`PartCreate`/`PartUpdate` 的 `ai_source` 经服务端校验后写 AI 来源记录与审计；未知/重复候选提示，不自动创建档案/分类/制造商/模板。
- Datasheet 解析：pypdf 本地文本层提取（资源限制、无脚本执行）；AI 输出经 Schema 校验后入候选表，保留页/证据、min/typ/max、条件、资格（含典型值提示）、变体冲突与审核状态；支持逐项编辑/确认/拒绝/变体验证/事务应用；未映射、无证据、未知/不兼容单位、变体冲突不能批准/写入。OCR/视觉能力未实现并明确标识。
- 自然语言搜索：AI 输出受控结构（parts/projects/shortage/purchase_orders/part_usage），服务端解析并执行现有业务服务；参数单位规范化（含 mΩ）；拒绝未知/歧义/额外字段/任意 SQL；API Token 目标 Scope 检查。
- 器件比较：确定性服务复用 PartService/单位/库存/附件与已确认测试条件；缺失定义/值/测试条件不一致明确标注；可选 AI 摘要仅基于计算结果；不依赖 AI。
- 前端：系统 AI 配置/MCP/Webhook 标签；物料表单 AI 候选面板；物料详情 Datasheet 审核/应用；独立 AI 搜索页；器件比较页；AI 搜索/比较从物料列表/详情入口；外部发送确认与管理员数据处理策略展示。

### 迁移、依赖与质量

- Alembic 新 revision `d5f8a2c9e1b7`（`down_revision=b1e4f7a9c2d3`）：新增 `ai_jobs`、`ai_extraction_candidates`、`webhook_subscriptions`、`webhook_events`、`webhook_deliveries` 及索引/约束，保留 v1.0.0 所有既有列语义。
- 新运行时依赖：`mcp==1.30.0`、`pypdf==7.4.1`；传递依赖已入 `requirements.lock`；用途/维护/安全说明见 [development.md](development.md)、[security.md](security.md) 与 ADR-0006/0007。
- 新增测试：`tests/test_ai.py`、`tests/test_webhooks.py`、`tests/test_mcp.py`、`tests/test_mcp_client_integration.py`、`tests/mcp_client_helpers.py`；扩展迁移测试覆盖 V1.0→V1.1 SQLite/PostgreSQL 非空升级/回退。
- 版本号：后端、前端 package/lock、Dockerfile 标签与 Compose 镜像标签更新为 `1.1.0`；`.env.example` 和文档同步。

## 2. 验证摘要

| 检查 | 结果 |
|---|---|
| 后端 SQLite 全量 | **165 passed, 5 skipped**（最终运行，含新功能与回归） |
| 后端 PostgreSQL 全量 | **169 passed, 1 skipped** |
| 官方 MCP 客户端真实 HTTP | 通过 |
| v1.0.0 非空数据升级 SQLite/PostgreSQL | 通过（升级/回退；保留用户/角色/物料/库存/BOM/采购/收货/附件/设置/API Token/外部来源） |
| 前端 Vitest | **57 passed** |
| 前端类型检查/生产构建 | 通过 |
| Ruff | 通过 |
| Python 依赖审计（`pip-audit -r requirements.lock`） | **无已知漏洞** |
| 前端生产依赖审计（`npm audit --omit=dev`） | 无已知漏洞 |
| v1.1.0 备份恢复演练 | SQLite/PostgreSQL 各 19/19 检查通过；新 AI/Webhook 表为空计数核对，生产主机未执行 |
| MkDocs 严格构建 | 通过（`mkdocs build --strict`） |
| Docker 构建/启动/升级 | 未执行（Docker 守护进程不可用） |
| 真实 AI Provider/DigiKey 实网验收 | 未执行（无合法授权凭据） |
| 真实 Authelia/目标 MCP 客户端/Webhook 接收端 | 未执行/未完成 |
| 新页面 360px/浏览器 E2E | 未完成；既有 v1.0 E2E 基线保留 |
| 独立安全审计/镜像扫描/生产恢复演练 | 未执行 |

## 3. 明确未验证/待办

1. 真实 AI Provider（至少一个经授权、实际环境）验证，包括真实输出 Schema、超时/限流、数据使用条款、PDF 提示注入与模型质量。
2. 真实 DigiKey 或其他供应商凭据的 API-02 实网验证（v1.0.0 遗留）。
3. Docker 镜像构建、空库启动、v1.0.0 数据卷升级、健康检查、反向代理/HTTPS、镜像扫描。
4. 真实 Authelia 与目标 MCP 客户端（尤其 OAuth-only 客户端）兼容性验证；MCP 当前只验证官方 Python SDK 客户端。
5. 真实 Webhook 接收端（如 ntfy 桥接/自建服务）内网白名单与网络策略端到端验证。
6. 独立安全审计/渗透测试；重跑生产/部署环境的备份恢复演练。
7. 新页面 360px 与浏览器 E2E；MCP 17 个工具逐一真实数据的客户端覆盖。
8. 许可证仍待项目所有者确定；未经授权不提交、不推送、不创建 tag、不发布镜像/Release。

## 4. 文档

需求、ADR、README、AGENTS、CHANGELOG、FEATURES、ROADMAP、ARCHITECTURE、API、security、configuration、deployment、development、user-guide、backup、QA/验收/实现状态与 MkDocs 导航已同步；v1.0.0 文档与报告保留为历史。
