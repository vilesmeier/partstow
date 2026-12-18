# Changelog

本文件记录 PartStow 已实际完成的变更。采用 Keep a Changelog 的基本结构，并遵循 Semantic Versioning。

## [Unreleased]

（1.0.0 变更见下方；已按维护者授权提交、推送并创建 v1.0.0 tag；未发布 Docker 镜像或 Release 产物。）

## [1.1.0] - 2026-12-18（已创建并推送 tag `v1.1.0`；未发布镜像/Release）

> 本次完成 v1.1.0 实现与验证，并已按用户授权提交、推送并创建/推送 tag `v1.1.0`；**未发布 Docker 镜像/Release**。真实 AI Provider 凭据、Docker 实机、真实 Authelia/目标 MCP 客户端兼容性、独立安全审计仍待外部条件。证据见 [V1.1.0 实现状态](docs/implementation-status-v1.1.0.md) 与 [V1.1.0 验收报告](docs/acceptance-v1.1.0.md)。

### Added

- MCP Server（MCP-01～04）：官方 `mcp==1.30.0` Python SDK、Streamable HTTP 只读端点 `/mcp`（同时接受 `/mcp/`）；17 个只读 Tools（search_parts、get_part/parameters、compare_parts、get_alternative_parts、get_datasheet_links、get_stock/locations、get_low_stock_parts、list/get projects、list/get boms、analyze_shortage、list_purchase_orders、get_incoming_stock、get_part_usage）、5 个 Resources 模板、5 个科研 Prompts；现有 API Token 自定义 Bearer + Scope/RBAC、每次 Tool/Resource 调用重新校验、审计 `mcp.tool_call`/`mcp.resource_read`、限流/并发/请求体/分页限制；默认关闭、管理员可在系统管理启停；不提供写工具、SQL、文件或命令访问。真实 MCP Python SDK 客户端端到端测试通过。
- Webhook（WH-01～03）：订阅 CRUD/启停/过滤/密钥/超时/重试/测试投递；事务型 Outbox 事件 material.created/updated、inventory.received/issued、inventory.low_stock/stock_recovered（阈值状态变化）、bom.published、purchase.ordered/received/closed；数据库异步 Worker、HMAC-SHA256 签名/时间戳、有限指数退避、永久/临时错误区分、投递历史、手工重发、过期锁恢复；签名密钥 Fernet 加密、仅创建/轮换返回一次；SSRF 协议/端口/地址/重定向防护和显式内网主机白名单；事件至少一次语义。
- AI（AI-01～07）：OpenAI-compatible Chat Completions 适配器（超时/重试/并发/Token 用量）、服务端凭据环境/文件、连接测试、任务模型路由、全局启停；`ai_jobs` 异步任务队列和 `ai_extraction_candidates`；智能建档候选（外部结构化候选优先、分类/字段/参数/重复/来源/差异、人工填写与应用来源）；Datasheet 本地 PDF 文本层解析（pypdf）、页/证据、min/typ/max/条件/资格、单位规范化（含 AI 单位别名）、变体冲突、人工确认/编辑/拒绝/事务应用；受控自然语言查询（parts/projects/shortage/purchase_orders/part_usage）与 Token 目标 Scope；确定性器件比较和可选 AI 摘要。
- UI-09：系统管理“AI 配置”“MCP 服务”“Webhook”标签页；物料表单 AI 智能建档候选面板；物料详情 Datasheet 解析/审核/应用面板；独立 AI 自然语言搜索页；独立器件比较页（从物料列表勾选或详情加入）；AI 数据策略/外部发送确认提示；物料列表 AI 搜索/比较所选入口。
- 数据库迁移 `d5f8a2c9e1b7`（down_revision `b1e4f7a9c2d3`）：新增 `ai_jobs`、`ai_extraction_candidates`、`webhook_subscriptions`、`webhook_events`、`webhook_deliveries` 及索引/约束；不修改 v1.0.0 列语义。
- 测试与 QA：后端 AI/Webhook/MCP/比较/迁移测试与官方 MCP 客户端真实 HTTP 集成测试；v1.0.0 非空库升级到 v1.1.0 的 SQLite/PostgreSQL 测试；前端新增页面类型检查/构建；文档与 ADR-0006/0007。
- 新运行时依赖：`mcp==1.30.0`（官方 MCP Python SDK，流式 HTTP/FastMCP 协议实现）与 `pypdf==7.4.1`（纯 Python PDF 文本层提取），均已锁定到 `requirements.lock`；未引入 Redis/向量数据库/MinIO/本地模型服务。

### Changed

- 版本号、后端包、前端包、package-lock、Docker 镜像/Compose 标签更新为 `1.1.0`；`.env.example` 增加 AI/MCP/Webhook 配置；运行时系统设置增加 `ai_provider_config`/`mcp_server_config`。
- API Token Scope 映射扩展至 `/ai`、`/webhooks`（禁止 Token）、`/mcp`（禁止 Token，协议端点使用自定义 Bearer）、`/compare`；AI 数据源/附件和任务结果额外要求 `attachments:read`。
- PartService/InventoryService/ProjectService/PurchaseService 在业务事务内加入 Outbox 事件与 AI 来源校验/候选应用钩子；不改变既有库存/BOM/采购事务语义。
- OpenAPI 元数据、文档导航、README、AGENTS、ROADMAP、FEATURES、架构、API、安全、配置、开发、部署、用户指南和备份说明同步到 v1.1.0；v1.0.0 文档与报告保留为历史。

### Fixed

- 修复 Webhook 签名密钥在普通 API 响应/投递历史中出现的问题（当前只返回 `has_secret`；原始密钥仅创建/轮换一次）。
- 修复 MCP 多 TestClient/lifespan 复用同一 Session Manager 导致的启动错误；每个 app lifespan 重建 MCP runtime。
- 修复低库存初始空库存收到首批库存时误报“恢复”的问题：仅对 `low_stock` 状态阈值变化发送低库存/恢复事件。
- 统一 v1.0.0 迁移测试到显式 V1 head，并新增独立 V1.1.0 非空数据升级/回退测试，避免把“最新 head”误当作固定版本。

### Security

- AI/MCP/Webhook 默认最小暴露：AI 默认关闭且凭据只在服务端；MCP 默认关闭、只读且不提供写 Tool/SQL/文件/命令；Webhook 订阅/密钥仅系统管理员管理。
- AI 输入/输出边界：文档、供应商和用户内容作为不可信数据处理；Output Schema 使用 `extra=forbid`；提示注入、额外 SQL 字段/未知字段被拒绝；未映射/未知单位/变体冲突/缺证据候选不能直接写入；AI 候选和 Datasheet 应用均需人工确认与审计。
- MCP 认证/审计：Bearer API Token、现有 RBAC/Scope、每次调用重新校验、撤销/禁用立即失效、失败/成功调用审计、请求体/并发/频率/分页限制；不宣称完整 OAuth。
- Webhook：HMAC-SHA256 签名/时间戳、至少一次去重依据、Fernet 加密密钥、SSRF 地址/端口/协议/重定向防护、白名单式内网访问；错误信息与日志不含密钥。
- 真实 AI Provider、Docker、目标 MCP 客户端/Authelia 兼容性和独立安全审计仍未完成，不得据此宣称生产安全验收通过。

### Verification

- SQLite/PostgreSQL 后端全套测试、迁移与 v1.0.0 非空库升级；前端 Vitest/构建与类型检查；Ruff；官方 MCP Python SDK 客户端真实 HTTP 端到端。具体数字与未执行项见 [V1.1.0 验收报告](docs/acceptance-v1.1.0.md)。

## [1.0.0] - 2026-12-18

> 已按维护者授权提交、推送并创建 v1.0.0 tag；未发布 Docker 镜像或 Release 产物。真实供应商 API 凭据验收、Docker 实机、独立安全审计和许可证仍待维护者确认，验证范围与未执行项见 [V1.0.0 实现状态](docs/implementation-status.md)、[V1.0.0 验收报告](docs/acceptance-v1.0.0.md) 与 [发布说明](RELEASE_NOTES_v1.0.0.md)。

### Added

- 外部物料集成模块：统一 Provider 接口（`search()` / `detail()` / `normalize()`）、注册表、统一候选模型、技术参数保守标准化、字段缺失提示、单位/类型/精度映射状态；外部查询在数据库事务外执行。
- DigiKey 官方 Product Search API v4 适配器（OAuth2 client credentials）；凭据只从 `PARTSTOW_DIGIKEY_CLIENT_ID` / `PARTSTOW_DIGIKEY_CLIENT_SECRET`（或 `_FILE`）读取，支持服务端超时、有限重试、遵守 `Retry-After`、本机限流、短期缓存与最近状态；不读取价格/币种/成本。
- Provider 管理接口与管理页面：启用/禁用、超时/限流/缓存配置、凭据状态、连接测试、最近成功/错误；未配置凭据或禁用时不能查询，未配置凭据时不能启用。
- 外部候选 API：按 MPN/SKU/关键词/制造商查询、分页、详情、分类参数映射、与本地物料的字段/参数差异对比、重复候选提示、逐字段/逐参数人工确认应用、从候选建档、来源追溯和审计；默认不覆盖已有数据、空值不覆盖、关键字段显式确认、revision 并发冲突；不自动创建/覆盖参数模板。
- 外部故障降级：未配置、禁用、凭据错误、超时、DNS/网络失败、429、5xx、响应格式异常、空结果、部分字段缺失均有明确处理；错误体与日志不含凭据；本地业务不受外部 Provider 可用性影响。
- API Token 与 Scope：`api_tokens` 表、`pst_` 前缀高熵令牌、SHA-256 摘要、仅创建时显示一次、创建/列表/撤销、过期时间、最近使用时间、状态、每用户上限；Scope 授权与 RBAC 取交集，路径族 + 权限双层强制，系统管理/用户/审计/令牌管理/Provider 配置禁止 Token 访问；用户禁用/降权/令牌撤销/过期即时生效；写审计 `api_token.create` / `api_token.revoke`。
- 前端页面：新建物料页外部候选查询、字段选择与参数映射；物料详情“外部信息更新”并排对比/逐字段确认/资料链接关联/来源记录；系统管理“外部 API”配置与连接测试、“API 令牌”管理与示例；独立“API 令牌”页（所有登录用户可管理自己的 Token）；移动端适配。
- OpenAPI 元数据完善：SessionAuth/BearerAuth 安全方案、统一 ErrorEnvelope、401/403/default 响应、CSRF 头说明、外部/令牌接口和 Scope 说明。
- 运维与测试：Alembic 迁移 `b1e4f7a9c2d3`、QA 性能基准脚本（20,000 物料/100,000 流水）、SQLite/PostgreSQL 备份恢复演练脚本（真实 `partstow backup`、隔离恢复与 19 项核对）、真实供应商凭据验收脚本（无凭据时退出 2/`not_configured`，不冒充通过）、v1 安全/Token/外部 API/迁移/备份自动化测试、CI 依赖审计/镜像扫描/Compose 校验/容器健康检查；新增 Gitea→GitHub 镜像推送、GitHub Release→GHCR 发布和 GitHub Pages 文档 workflow 说明。

### Changed

- 应用版本、后端包、前端包、Docker 镜像/Compose 标签更新为 `1.0.0`；`.env.example` 增加外部 Provider 与调优变量；Compose 增加 `no-new-privileges` 与 `cap_drop: ALL`。
- 物料列表搜索优化：标签先解析为匹配标签 ID，避免逐行扫描标签关联；在无库存状态筛选时计数不再聚合库存子查询；物料列表/搜索/流水列表增加查询索引（`parts.status`、`stock_movements.occurred_at`）。
- 外部资料链接只作为外部链接附件按需保存，不自动下载或抓取；候选快照/缓存不持久化供应商原始载荷。
- 错误/安全响应：全局 CSP、`Cross-Origin-Opener-Policy`、`X-Permitted-Cross-Domain-Policies`、API `Cache-Control: no-store`、HTTPS 下 HSTS；请求体大小预检查；XLSX 归档条目数/解压大小/路径校验、导入列数限制。
- 文档全面更新至 V1.0.0，新增 ADR-0004/0005、V1.0.0 实施计划/实现状态/验收报告，V0.2.0 状态归档。

### Fixed

- 修复物料搜索在 20,000 条数据、5 并发下 p95 超过 500 ms 的问题（测试环境优化后 p95 约 362 ms）。
- 修复后端在资源受限/大事务下不必要聚合导致的额外查询开销（列表计数改为仅计物料行）。
- 修复并补充 API Token 在禁用用户、降权、撤销、过期时的即时失效路径，以及 Token 访问附件/管理接口的 Scope 限制。
- 保持 v0.2.0 已有 BOM/采购/库存/导入导出回归测试全部通过，未发现需要修复的 P0/P1 行为回归。

### Security

- API Token 只保存摘要和前缀；Token 不出现在列表、审计或日志；Token 请求不依赖 CSRF 但强制 Scope + RBAC；拒绝 URL 查询参数方式。
- 收窄 Token 聚合读取范围：仪表盘需同时具备四个领域读取 Scope；导出需 `data:export` 加被导出资源读取 Scope，防止窄 Scope Token 通过聚合/导出接口读取无关领域数据。
- 外部 Provider 凭据只在服务端读取；响应、审计、日志和前端不包含完整凭据；连接测试与错误日志只记录 Provider、安全错误类型、上游 request id 和请求 ID。
- XLSX 导入新增 zip bomb/条目数/路径穿越防护；SQLite/PostgreSQL 下载与预览继续按实际内容与授权控制。
- 新增安全测试覆盖安全响应头、无 CORS 通配、请求体超限、XLSX 不安全路径、Token 附件越权、OpenAPI 契约。
- 依赖审计：Python 运行时依赖 `pip-audit` 无已知漏洞；前端生产依赖 `npm audit --omit=dev` 无漏洞。前端 devDependencies（vitest/tinypool 等）审计存在 8 个已知问题且当前锁定版本无上游修复，仅影响测试工具链、不进入运行镜像，详见 [security.md](docs/security.md)。
- 增加 Ruff 安全规则静态扫描（S 规则，排除项已记录）并加入 CI；修复新增 Token 代码中的运行时断言。

### Performance

- 记录真实测试环境与结果于 [docs/qa/performance-v1.0.0.json](docs/qa/performance-v1.0.0.json)：SQLite/uvicorn 单进程、20,000 物料、100,000 流水、5 并发读；普通分页 p95 约 137 ms、MPN 搜索 p95 约 362 ms、全局搜索 p95 约 333 ms、500 行 CSV 导入约 5.0 s；并发出库与并发收货均按预期拒绝超量。

### Database

- 新增 `api_tokens` 与 `external_data_records` 表；为 `parts.status`、`stock_movements.occurred_at` 增加索引。
- 迁移测试覆盖 SQLite/PostgreSQL 空库升级、v0.1.0→v1.0.0、v0.2.0 非空数据升级到 v1.0.0 并保留用户、角色、OIDC 身份关联、物料、参数、库位、批次、结存、流水、项目/BOM 版本/行、采购需求/订单、收货、附件与设置；v1 迁移可回退。

### API

- 新增 `/api/v1/api-tokens`、`/api-tokens/{id}/revoke`、`/external/*` 系列接口；物料详情新增增量字段 `external_sources`；`/meta` 新增 `api_scopes`。
- 既有 `/parts` 等接口契约保持兼容；OpenAPI 现在声明 Bearer/会话认证与统一错误信封。

### Known limitations / not executed

- 真实供应商 API（DigiKey）尚未提供合法凭据并完成联网验收，API-02 未通过实网验收；不得仅凭 Mock 契约测试标记通过。
- 当前环境无 Docker 守护进程权限，Docker 镜像构建/容器启动未在本机执行；CI 已配置构建、健康检查与镜像扫描，Compose 文件已通过 `docker compose config -q`。
- 未在本版本重跑真实 Authelia 实例；未执行独立安全审计/渗透测试；镜像扫描在本地未执行（CI 配置）。
- 未实现独立采购收货冲销/更正流程；P3 功能（库存预留、通知、多语言、主题、额外供应商、深度集成等）未纳入；许可证未确定。
- 真实备份恢复演练仅使用合成数据并在隔离临时目录完成；RPO/RTO 仍是设计目标而非保证值；PostgreSQL 恢复仅通过自动化往返测试。

## [0.2.0] - 2026-12-18

> 开发树版本；未创建 v0.2.0 tag、未推送、未发布镜像。验证范围和未执行项见 [V0.2.0 实现状态](docs/implementation-status.md)。

### Added

- 项目模块：项目编号、负责人、资料/代码/EDA 链接、归档/恢复、项目下多个 BOM。
- BOM 模块：版本草稿/发布/归档、版本复制、行位号与原始字段、独立数量和单位、手工匹配、发布时物料身份与有效参数快照、已发布版本只读。
- BOM CSV/XLSX 导入：Altium/EDA 常见字段别名、目标草稿版本、字段映射、内部编号与制造商+MPN 精确匹配、候选和未匹配行保留、重复位号/非法数量检查、单位待处理告警。
- 缺料分析：计划制作数量、按物料聚合单台需求、正常可用量、在途、实时/预计缺料、库存位置、未匹配/单位/精度/溢出 pending 行。
- 缺料转采购需求：实时或预计口径、确认数量、项目/BOM/版本/计划/原始行快照来源、来源去重、取消后重新生成。
- 采购需求：手工、缺料和低库存来源；待确认修改、确认、取消、分配和剩余数量；低库存生成创建/跳过结果。
- 采购合并预览：按物料汇总源需求、只抵扣一次共享可用量和已确认在途、合并前后/订单量/未覆盖量/来源及比例分配。
- 采购订单：手工草稿、从合并预览直接创建已下单订单；供应商和订单行、渠道、取消、部分关闭、带审计原因的数量调整；状态机和数量约束。
- 分批收货：同一请求支持多订单行/批次/库位/验收结果；合格、隔离、拒收；拒收不产生库存；有效收货累计、超量拒绝、关闭后拒绝；`Idempotency-Key`、并发订单行保护和失败整体回滚。
- 库存出库可选关联项目/BOM 版本，校验项目状态和 BOM 归属；流水新增项目、BOM 版本和收货关联及筛选；冲销复制项目关联并拒绝采购收货流水。
- 物料定向替代关系（备注、禁自关联、去重、不自动计入原库存）；删除和单位修改保护扩展到 BOM/采购/替代引用。
- 附件预览：按实际文件字节识别 PNG/JPEG/GIF/WebP/BMP/PDF 后安全内联；其余内容、主动内容和外链不预览；预览响应带 nosniff、受限 CSP 和私有缓存策略。
- BOM、缺料、采购需求、采购订单 CSV/XLSX 导出，沿用公式注入保护。
- 物料详情补充在途、项目引用、采购历史；仪表盘补充项目数量、在途按单位汇总、待处理 BOM 行、待确认采购需求、待收货订单及订单摘要。
- 新增 `bom.write` 和 `purchase.write` 权限；Admin/Editor 可维护 BOM 和采购，Operator 保留库存写入并可执行项目领用，Operator/Viewer 对 BOM/采购只读。
- 前端新增项目、BOM 版本/缺料、BOM 导入目标选择、采购需求/合并预览、采购订单/收货、物料替代/附件预览、项目领用选择和扩展仪表盘页面与组件。
- Alembic 迁移 `f93d81d608cb`（从 `372e7769954c` 升级）新增项目/BOM/采购/分配/收货表和库存流水关联；BOM 导入任务类型。
- 迁移与备份测试扩展到真实 V0.1.0 非空数据升级、V0.2.0 新表数据恢复和 PostgreSQL 双库矩阵。

### Changed

- 应用版本更新为 `0.2.0`，本地 Compose 开发镜像标签更新为 `partstow:0.2.0-dev`。
- 合并采购需求经合并预览确认后直接生成 `ordered` 订单；手工独立采购订单仍使用可编辑草稿。
- 物料详情和列表补充在途；附件视图补充 `previewable`；导入、导出、流水、仪表盘和权限文档与当前工作流对齐。
- 文档、ADR-0003 和实现状态补充 V0.2.0 行为、边界及未验证项；V0.1.0 实现状态归档。

### Security

- BOM/采购权限由后端强制，前端隐藏不能替代授权；缺料转采购需求要求 `purchase.write`，BOM 导入要求 `bom.write`。
- 收货、订单数量/状态、批次异常、库存/流水、审计和幂等记录同事务；并发不超收；通用库存冲销不能改写采购收货数量。
- 采购收货权限和项目领用权限分离；项目/BOM 归属、项目归档和物料状态由服务端校验。
- 已发布 BOM、有效收货和库存流水不提供通用修改/删除接口；存在 BOM、采购或替代引用的物料不能删除。
- 附件预览按实际内容检测，禁止把 HTML/SVG 或伪装扩展名当图片/PDF 内联；外部链接不抓取。

### Known limitations / not executed

- 当前环境无法访问 Docker 守护进程，Docker 镜像构建与 Compose 启动未实际执行；真实反向代理、生产 PostgreSQL 拓扑和生产环境恢复演练仍未验证。
- 独立采购收货冲销/更正流程尚未实现；通用库存冲销明确拒绝采购收货关联流水。
- 库存预留、通知、外部物料 API、API Token、国际化、主题和第三方深度集成尚未实现。
- 没有独立安全审计、镜像扫描、正式性能压测和发布验收；生产 RPO/RTO 仍是目标而非已测结果。
- 未提交、未推送、未创建 v0.2.0 tag 或发布镜像；许可证仍待项目所有者确定。

## [0.1.0] - 2026-12-18

> 历史基线；附注 tag `v0.1.0` 已创建并推送，未发布正式镜像。发布门禁与验证记录见 [V0.1.0 实现状态](docs/implementation-status-v0.1.0.md)。

### Added

- 建立 V0.1.0 后端工程：FastAPI/Pydantic/SQLAlchemy 2.x/Alembic，配置从 `PARTSTOW_*` 读取并严格校验。
- 本地管理员 CLI（`partstow admin create|reset-password`）、Argon2id 密码、数据库会话、HMAC 签名 Cookie、CSRF、登录失败节流、账号启用/禁用。
- 原生 OIDC Authorization Code + PKCE：发现文档、JWKS 验签、issuer/audience/nonce/state 校验、group→role 映射，测试 IdP 覆盖成功与失效路径。
- Admin/Editor/Operator/Viewer 后端 RBAC、用户管理、系统设置与状态接口、密码修改。
- 结构化 JSON 日志、请求 ID、统一错误体、健康存活/就绪检查、审计日志。
- 分类树、参数模板（文本/数值/布尔/枚举）、继承与兼容覆盖、单位族换算、范围与必填校验、现有值/子分类兼容检查。
- 物料档案、内部编号自动生成、MPN+制造商重复候选、标签、封装、多个供应商渠道、批量编辑预览/提交。
- 制造商与供应商独立维护、规范化名称查重、状态与引用保护。
- 库位树、正常/隔离可用性、批次、库存结存、不可变库存流水。
- 手工入库、出库、移库、盘点调整、冲销；固定精度整数记账、条件更新、幂等键、事务回滚、双数据库并发验证。
- 最低库存/缺货状态（仅按正常可用量）、库存历史过滤、仪表盘与全局检索。
- 本地附件上传/授权下载/删除、外部链接、大小与扩展名限制、SHA-256 元数据。
- CSV/XLSX 物料及期初库存导入：字段映射、预览、错误/重复候选、动态参数 `param:<key>` 导入、更新模式、选定行原子提交、任务记录、重复期初文件阻止。
- 物料/库存/流水 CSV/XLSX 导出，保留单位与参数值；参数范围等筛选。
- Vue 3 + TypeScript + Vite + Naive UI 前端，含登录、OIDC 入口、响应式导航、仪表盘、物料、目录、分类/参数、库位、库存操作、附件、导入、系统管理页面。
- 单容器 Dockerfile、SQLite/PostgreSQL Compose（默认命名数据卷与环境变量会话密钥，避免非 root 容器读取 Compose secret 的权限问题）、入口迁移/命令透传、GitHub/Gitea Actions 流水线与 MkDocs 配置。
- `partstow backup create|restore`：SQLite Online Backup 或 PostgreSQL `pg_dump`/`pg_restore`，包含附件与 SHA-256 manifest；双库备份恢复往返自动化测试。
- Alembic 初始迁移与幂等键迁移；SQLite 升级/回退/再升级与 PostgreSQL 空库升级测试。

### Changed

- README、开发、配置、API、安全、部署、备份恢复和用户指南从规划稿更新为 V0.1.0 实现说明，并单独记录未验证/未执行事项。
- OIDC 登录页为未映射账号、禁用账号、发现失败、令牌交换失败、issuer/nonce 等错误显示明确提示。
- V0.1.0 创建了附注 tag `v0.1.0`，保留在开发基线；未发布镜像。

### Security

- 无默认管理员账号/密码；密码、会话令牌、CSRF、client secret 与 OIDC state 不进入日志或审计敏感字段。
- 上传随机存储键、路径清理、类型/大小限制、下载附件鉴权；外链协议与凭据校验且不自动抓取。
- 统一后端权限检查、CSRF 防护与禁用账号会话拦截；测试覆盖越权、附件访问、并发负库存和幂等冲突。

### Known limitations / not executed

- V0.1.0 时 Docker 镜像构建与 Compose 启动未实际执行；真实 Authelia 4.39.28 已验证登录、退出、group 映射、未映射/禁用拒绝和 IdP 不可达时本地管理员回退。
- 未执行独立安全审计、正式性能压测（N-01～N-09）或生产环境恢复演练。
- V0.1.0 时未实现 V0.2.0 的项目/BOM/采购功能及其后版本功能；许可证仍待项目所有者确定。

### Notes

- 仓库最初的需求与架构规划文档继续作为范围基线保留在 `docs/`；当前实现范围以 [docs/ROADMAP.md](docs/ROADMAP.md) 和 [docs/implementation-status.md](docs/implementation-status.md) 为准。
- V0.1.0、V0.2.0 和 V1.0.0 路线详见 [docs/ROADMAP.md](docs/ROADMAP.md)，不将计划功能写作已发布的变更。
