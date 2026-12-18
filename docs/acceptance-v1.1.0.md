# PartStow V1.1.0 验收报告

日期：2026-12-18　基线：tag `v1.0.0`（commit `cf10baf`）　开发树版本：`1.1.0`

状态：**开发树实现与本地验证完成，已按用户授权提交、推送并创建/推送 tag `v1.1.0`；未发布 Docker 镜像或 Release。** 需求见 [PartStow-v1.1.0-Requirements.md](PartStow-v1.1.0-Requirements.md)，实现状态见 [implementation-status-v1.1.0.md](implementation-status-v1.1.0.md)。

## 1. 功能验收矩阵

| 功能 ID | 验收结果 | 证据与说明 |
|---|---|---|
| MCP-01 | 通过（开发树） | 官方 `mcp==1.30.0` SDK，Streamable HTTP 路由 `/mcp` 与 `/mcp/`；默认关闭、管理员运行时启停；`tests/test_mcp.py`、`tests/test_mcp_client_integration.py`（真实 uvicorn + 官方 MCP Python SDK `ClientSession`） |
| MCP-02 | 通过（开发树，工具覆盖见下表） | 17 个只读 Tools；无写入/SQL/文件/命令工具；`tools/list` 校验全部名称；search/get/stock/compare/usage 等通过真实 HTTP 调用，返回值与 REST/业务服务一致 |
| MCP-03 | 通过（开发树） | 5 个 Resources 模板与 5 个 Prompts 可发现；Resource 读取与 Prompt 获取通过官方客户端；Resources/Tools 共用授权包装 |
| MCP-04 | 通过（开发树）；真实 IdP/商业客户端未验证 | Bearer API Token、Scope/RBAC、无匿名访问、撤销/禁用即时失效、审计、限流/并发/请求体/分页限制由自动化测试覆盖；未实现完整 OAuth discovery |
| WH-01 | 通过（开发树） | 订阅 CRUD/启停、事件校验、过滤、URL/SSRF 校验、密钥加密与隐藏、测试投递、密钥轮换、删除级联；`tests/test_webhooks.py` |
| WH-02 | 通过（开发树） | 事务型 Outbox；回滚不产生事件；低库存/恢复仅在阈值状态变化时触发；物料创建/更新、库存收发、BOM 发布、采购下单/收货/关闭事件均自动化验证 |
| WH-03 | 通过（开发树）；真实外部接收端未验证 | HMAC-SHA256/时间戳签名、重试/退避、手工重发、投递历史、过期锁恢复、SSRF 拒绝和受控白名单；真实 ntfy/外部网络未联调 |
| AI-01 | 适配器/契约通过；真实 Provider 未验证 | Provider 配置/连接测试/全局关闭/任务模型路由/用量日志/任务恢复通过；无合法真实 AI 凭据，不能标记真实 Provider 实测通过 |
| AI-02 | 部分通过（真实供应商聚合未验证） | 本地结构化候选优先、分类/字段/参数/重复/来源/差异、外部失败降级路径已实现并契约测试；真实 DigiKey 凭据缺失，真实外部聚合未实网验证 |
| AI-03 | 通过（开发树，契约传输） | 候选预览/字段差异/重复提示/人工选择/服务端 AI 来源校验/来源记录/审计；真实模型输出质量未验证 |
| AI-04 | 通过（开发树，合成 PDF/契约传输） | 本地 pypdf 文本层提取、页/证据、min/typ/max/条件/资格、变体冲突、缺证据阻止批准、无文本层明确降级；OCR/视觉未实现；真实 PDF/模型未验收 |
| AI-05 | 通过（开发树，契约传输） | mΩ 等单位的服务端规范化、逐项编辑/确认/拒绝、事务应用、未知单位/未映射/变体冲突不写入；真实模型提取质量未验收 |
| AI-06 | 通过（开发树，契约传输） | 1200 V/50 mΩ 条件经真实 PartService 只匹配真实物料；额外 SQL 字段被 Schema 拒绝；项目/缺料/采购/物料使用目标与 Token 目标 Scope 有自动化测试 |
| AI-07 | 通过（开发树，契约传输） | 确定性比较（单位、库存、缺失、测试条件、目标条件）不依赖 AI；AI 摘要只读比较结果；真实模型摘要未验收 |
| UI-09 | 已实现；构建/类型检查/Vitest通过；新页面 E2E 未执行 | 系统 AI/MCP/Webhook 页、物料 AI 候选与 Datasheet 审核、AI 搜索、器件比较页已实现；57 个 Vitest 测试与生产构建通过 |
| QA-04 | 部分通过（外部门禁未关闭） | SQLite/PostgreSQL 后端测试、迁移、官方 MCP 客户端、前端构建/测试、Ruff、依赖审计；真实 AI Provider、Docker、真实 Authelia/MCP 客户端、360px 新页面 E2E、独立安全审计未完成 |

## 2. QA-04 需求场景对照

| 需求场景 | 结果 | 证据/说明 |
|---|---|---|
| AI Provider 未配置或超时 | 部分验证 | 未配置/关闭返回明确 409（`tests/test_ai.py`）；超时/5xx 适配器和任务失败路径在代码中实现，未用真实网络超时做集成验证；核心业务测试不受影响 |
| 智能建档存在相同 MPN | 通过 | 预览返回重复候选与警告，不自动创建/合并；`tests/test_ai.py::test_ai_part_candidate_preview_duplicate_warning_and_apply_with_provenance` |
| AI 返回未知型号或单位 | 部分验证 | JSON Schema 拒绝额外字段/非法结构；未知参数不映射、未规范化候选不能批准；未对“未知单位”单独增加自动化用例 |
| Datasheet min/typ/max 与测试条件 | 通过 | 候选保存原始三值/条件/资格/页码/证据；单位规范化；人工批准后事务应用；`tests/test_ai.py::test_datasheet_parse_normalizes_units_and_requires_human_apply` |
| Datasheet 含不同器件变体 | 通过 | 多变体标记 `variant_conflict`，未确认不能批准；确认后仍保留证据；`tests/test_ai.py::test_datasheet_variant_conflict...` |
| 文档包含提示注入指令 | 部分验证 | 系统提示将文档/输入声明为不可信数据；模型无工具/数据库/文件能力；输出 Schema extra=forbid 拒绝额外 SQL 字段；真实对抗样本与真实模型未验收 |
| 自然语言搜索 1200 V、50 mΩ | 通过 | 真实 PartService 参数过滤只返回匹配物料，单位转换在服务端；`tests/test_ai.py::test_natural_language_search_runs_real_parameter_filter...` |
| 非法查询要求执行任意 SQL | 通过 | 不接受 SQL 字段/任意 SQL；受控查询服务执行；测试验证表/数据未被删除 |
| 比较不同温度下的 Rds(on) | 通过 | 已确认候选测试条件不同时标记不可比较；`tests/test_ai.py::test_deterministic_comparison_and_ai_summary` |
| MCP 未授权/过期/Scope 不足 | 通过 | 无 Token 401、无效/撤销 Token 401、窄 Scope 工具错误、Token 禁止管理端点；`tests/test_mcp.py` |
| MCP 查询库存及缺料 | 部分验证 | 库存工具与 REST/业务值一致；缺料工具调用相同的 ProjectService（未在 MCP 测试中单独构造 BOM 缺料场景） |
| MCP 尝试写库存 | 通过 | 无写入 Tool；tools/list 无 write 工具且只读注解 |
| Webhook 正常投递 | 通过 | 事件 ID、原始请求体签名、事件类型头、投递历史；`tests/test_webhooks.py` |
| 库存事务回滚 | 通过 | 事务内 Outbox 与回滚测试；`tests/test_webhooks.py::test_outbox_rollback_creates_no_event` |
| 接收端超时或失败 | 部分验证 | MockTransport 500 后按策略重试/失败；超时映射在发送器中实现；真实超时接收端未联调 |
| 应用重启后待投递任务 | 部分验证 | 新 Worker 实例/过期锁恢复并投递；不重复业务写入；完整进程重启 E2E 未执行 |
| 低库存持续存在 | 通过 | 仅在低库存状态阈值变化时触发，持续低库存不重复；阈值恢复触发 stock_recovered |
| Webhook 访问未批准内部地址 | 通过（拒绝）；受控内网目标未在真实网络验证 | 127.0.0.1 被拒绝；允许列表/端口配置路径与签名测试使用受控传输；真实 ntfy 内网未联调 |
| v1.0.0 非空库升级 | 通过（SQLite/PostgreSQL，见测试记录） | `tests/test_v1_migrations.py` 的 V0.2→V1.0 与 V1.0→V1.1 非空升级/回退；新表可写、旧数据/附件/Token/来源记录保留 |
| 禁用全部新增模块 | 通过（回归） | 全量 SQLite/PostgreSQL 测试在 AI/MCP 默认关闭、Webhook 无订阅配置下通过；v1.0 核心回归测试通过 |
| Docker 空库启动及已有数据升级 | 未执行 | 当前环境 Docker 守护进程不可用；Compose/镜像构建与实机升级需在 Docker 环境执行 |
| 360px 手机端主要流程 | 未完整执行 | 新页面使用既有响应式布局并通过构建；未在本环境运行新增页面的 360px Playwright E2E |

## 3. 验证命令与结果

后端测试使用临时 SQLite 或嵌入式 PostgreSQL，不连接生产数据。

| 项目 | 结果 | 说明 |
|---|---|---|
| 后端 SQLite | **165 passed, 5 skipped** | `backend/.venv/bin/pytest -p no:warnings`（含 AI/Webhook/MCP/比较、官方 MCP 客户端真实 HTTP、迁移/权限/回归） |
| 后端 PostgreSQL | **169 passed, 1 skipped** | `backend/.venv/bin/pytest --db=postgres -p no:warnings`（含 v1.0.0→v1.1.0 迁移；约 6 分 11 秒） |
| 前端单元测试 | **57 passed (7 files)** | `cd frontend && npm test -- --run` |
| 前端类型检查 | 通过 | `npm run typecheck` |
| 前端生产构建 | 通过 | `npm run build` |
| 官方 MCP Python SDK 客户端 | 通过 | 真实 uvicorn + 官方 `streamablehttp_client`/`ClientSession` 初始化、tools/list、tools/call、resources/templates/list、resources/read、prompts/list、prompts/get |
| Ruff 静态检查 | 通过 | `ruff check app tests scripts`；格式检查在最终复核中执行 |
| Python 依赖审计 | **无已知漏洞** | `pip-audit -r requirements.lock`（缓存指向可写目录） |
| 前端生产依赖审计 | 无已知漏洞 | `npm audit --omit=dev` 返回 0 vulnerabilities；前端 devDependencies 既有已知问题不进入生产镜像 |
| MkDocs 严格构建 | 通过 | `backend/.venv/bin/mkdocs build --strict -d /tmp/partstow-docs` |
| Docker 构建/启动 | 未执行 | 当前环境无 Docker 守护进程；不可标为通过 |
| 真实 AI Provider / DigiKey | 未执行 | 无合法授权凭据；AI 使用受控 HTTP 契约传输，不得标为真实实测 |
| 真实 Authelia / 目标商业 MCP 客户端 | 未执行 | 目标环境兼容性待验证；仅验证官方 MCP Python SDK 客户端 |
| 备份恢复演练 | 通过（SQLite/PostgreSQL，19/19 检查） | V1.1.0 使用真实 CLI 重新执行隔离恢复：SQLite 归档 29,071 字节/恢复+验证 1.93 秒，PostgreSQL 归档 26,891 字节/3.10 秒；报告 [SQLite](qa/backup-restore-v1.1.0.json)、[PostgreSQL](qa/backup-restore-postgres-v1.1.0.json)。AI/Webhook 新表为空时随备份恢复并核对计数；生产主机演练未执行 |
| 新页面 360px/E2E | 未完成 | 新页面已通过类型检查/构建；浏览器 E2E 待补 |
| 独立安全审计/渗透测试 | 未执行 | 当前环境不具备条件，不得宣称通过 |

## 4. 升级方法（v1.0.0 → v1.1.0）

1. **停止写入并备份**：按 [backup.md](backup.md) 使用 v1.0.0 软件生成并校验备份，记录当前版本与 schema `b1e4f7a9c2d3`。不要使用 v1.1.0 软件直接恢复 v1.0.0 归档（`app_version` 不一致会拒绝）。
2. **准备配置**：阅读新版本 CHANGELOG 与 [configuration.md](configuration.md)；AI/MCP/Webhook 默认关闭/无需配置即可启动。若需要 AI，在服务端环境变量或受保护文件配置 `PARTSTOW_AI_API_BASE`、`PARTSTOW_AI_MODEL` 及（需要时）API Key；MCP 默认关闭，可在启动后由管理员启用；Webhook 预览接收端需配置允许主机/端口。
3. **升级代码/镜像到 1.1.0**：应用入口 `docker/entrypoint.sh` 会执行 `alembic upgrade head`；手动部署执行 `alembic upgrade head`。目标迁移 head：`d5f8a2c9e1b7`，`down_revision=b1e4f7a9c2d3`。不要在多个进程同时迁移。
4. **启动并验证**：确认 `/api/v1/health/live`、`/health/ready`、管理员登录、物料/库存/项目/采购查询与一个受控写入流程；检查 v1.0 原有用户、角色、Token、附件、BOM/采购数据仍可访问。新表为空不要求回填。
5. **验证新增模块（可选）**：管理员在“系统管理”检查 AI 配置/连接测试（需真实凭据）、MCP 启停与状态、Webhook 测试投递与投递历史；关闭 AI/MCP 时回归核心业务流程。
6. **回退**：若升级失败，停止写入并使用升级前备份与 v1.0.0 软件恢复；当前不支持 v1.1.0 软件直接恢复 v1.0.0 归档。数据库迁移本身可执行 `alembic downgrade b1e4f7a9c2d3`，但生产回退仍应使用备份并核对数据。
7. **新增配置同步**：`.env.example` 与 [configuration.md](configuration.md) 已包含 AI/MCP/Webhook 变量；`PARTSTOW_SECRET_KEY` 用于会话 Cookie 和 Webhook 密钥加密，更换后既有 Webhook 密钥需重新设置/轮换。

## 5. 已知问题、限制与未验证项

- **真实 AI Provider 未验证**：无合法授权凭据/模型服务；AI 仅完成适配器、结构化契约、MockTransport 故障与安全边界测试，真实模型质量、响应兼容性、成本/配额及数据使用条款未验收。AI-01/02/04/07 的对应真实集成不得标记为通过。
- **OCR/视觉未实现**：Datasheet 仅解析文本层 PDF；扫描件返回明确降级错误。PDF 文本层页数/字符/字节有限制。
- **MCP 不是完整 OAuth Resource Server**：仅支持自定义 Bearer API Token；OAuth-only 客户端（含部分商业/桌面客户端）可能无法直接接入，需网关或后续实现。官方 MCP Python SDK 客户端已验证，真实 Authelia/目标客户端兼容性未验证。Tools 列表对所有有效 Token 可见，调用按 Scope 拒绝。
- **Webhook 真实接收端未验证**：HMAC、重试、手工重发、历史、恢复和 SSRF 拒绝由受控传输测试覆盖；真实 ntfy/外部接收端、真实超时和生产出站网络策略未联调。至少一次语义要求接收端按 `event_id` 去重；DNS rebinding 检查与连接之间仍有残余窗口，应以出站网络策略兜底。更换应用密钥后既有签名密钥无法解密，需重新设置/轮换。
- **Docker/反向代理未验证**：当前环境无法使用 Docker；镜像构建、空库启动、v1.0.0 数据卷升级、健康检查、反向代理/HTTPS、镜像漏洞扫描与真实 Authelia 组合未在本环境执行，不能标为通过。
- **独立安全审计未执行**：Ruff/依赖审计/自动化安全测试不等同于独立渗透测试；真实 AI Provider/目标 MCP 客户端/Webhook 接收端的安全边界仍需目标环境验证。
- **备份恢复演练**：V1.1.0 已在当前开发环境用合成数据重新执行 SQLite/PostgreSQL 完整恢复演练（各 19 项检查通过，含新表计数；但未填充 AI/Webhook 业务数据）；生产主机、生产数据规模与真实附件/密钥备份恢复仍待目标环境执行。备份不包含应用密钥/OIDC secret，需单独备份。
- **新页面 E2E/360px**：新增页面完成类型检查/构建，未补齐新增页面的浏览器端到端与 360px 移动端用例；旧有 v1.0 基线保留。
- **Linux 许可证未确定**；未发布镜像/Release。
- **工具覆盖**：MCP 的 17 个工具均注册并做了统一授权/列表检查，但自动化端到端只实际调用了部分读取工具；缺料/项目/采购等工具通过复用现有服务实现，未在 MCP 客户端层逐一构造数据验证。

## 6. 结论

v1.1.0 开发树的代码、数据库迁移、前端、API、双库自动化测试、官方 MCP Python SDK 客户端真实 HTTP 集成和主要文档已实现。由于真实 AI Provider、真实 DigiKey、Docker、真实 Authelia/目标商业 MCP 客户端、独立安全审计和新页面完整 E2E/360px 验证尚未完成，本报告**不将 v1.1.0 标记为正式发布验收通过**；提交、推送及 tag `v1.1.0` 已按授权完成；上述未验证项必须在目标环境补验并记录后，再另行决定镜像与 Release 发布。
