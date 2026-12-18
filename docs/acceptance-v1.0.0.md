# PartStow V1.0.0 Stable — 稳定版本验收报告

> 历史版本记录：当前开发树为 V1.1.0，见 [V1.1.0 验收报告](acceptance-v1.1.0.md)。本文保留为 v1.0.0 tag 的验收历史。

日期：2026-12-18　版本：`1.0.0`　状态：**已按维护者授权提交、推送并创建/推送 tag `v1.0.0`；未发布 Docker 镜像或 Release 产物**

> 本报告按任务要求区分：**已实现、已验证、验证失败、尚未验证、未获准延期**。除维护者明确批准外，不把未验证或未执行项写成通过；P3 功能不属于本版本范围。证据文件：`docs/qa/performance-v1.0.0.json`、`docs/qa/backup-restore-v1.0.0.json`、[实现状态](implementation-status.md)、[FEATURES](FEATURES.md) 第 6 节。许可证仍未确定，未擅自选择。

## 1. v1.0.0 开发完成情况

已实现并验证：API-01 外部 Provider 适配层、API-03 人工确认/合并/来源追溯、API-04 故障降级、SYS-10 API Token 与 Scope、UI-08 相关页面、QA-03 性能基准与 SQLite 恢复演练，以及全部 P0/P1 回归、双数据库迁移、OpenAPI/文档/CI/部署配置更新。

**未完全达到正式发布门禁**：API-02 真实供应商 API 凭据验收未执行（无授权凭据）；Docker 镜像构建/容器启动/镜像扫描在本机因 Docker 守护进程不可用未执行（CI 已配置）；真实 Authelia 回归未在本版本重跑；独立安全审计/渗透测试未执行；生产主机恢复演练未执行；许可证未确定。以上项目均未获准延期，仍需维护者确认/补验证或书面批准。

## 2. P0、P1、P2 验收矩阵

- **P0**：全部现有 P0 自动化回归通过（物料/分类/参数/库位/库存/导入导出/附件/认证/RBAC/备份/迁移/UI）。逐 ID 状态见 FEATURES 第 6 节；其中 SYS-01 的 Docker 实机验证与 SYS-05 的真实 Authelia 回归未在本环境执行，不标记为完全通过；其他项为自动化验证通过。
- **P1**：MAT-06、ATT-03、INV-09、PRJ-01～06、PUR-01～07、DATA-06、UI-05～06、QA-02 全部回归通过（含并发、幂等、回滚、BOM 发布锁定、项目领用、导出、浏览器 Workflow）。
- **P2**：

| ID | 状态 | 证据/缺口 |
|---|---|---|
| API-01 | 已实现、已验证 | 统一接口/候选模型/配置/超时/重试/限流/缓存/错误；`test_external_api.py`、`test_external_normalize.py` |
| API-02 | **已实现、未实网验证** | DigiKey 官方 API v4 适配器 + 受控 HTTP 契约测试；缺少维护者确认的供应商选择/条款和合法 API 凭据，不得标记通过 |
| API-03 | 已实现、已验证（自动化） | 字段/参数差异、逐项确认、空值保护、来源记录/审计、revision 冲突、创建/更新；真实候选浏览器流程待凭据 |
| API-04 | 已实现、已验证 | 未配置/禁用/认证失败/超时/DNS/429/5xx/响应异常/空结果降级；本地业务不受影响；敏感凭据不泄露测试 |
| SYS-10 | 已实现、已验证 | 创建/一次性显示/列表/撤销/过期/Scope/RBAC/禁用/降权/审计；后端测试 + 浏览器 E2E + 安全测试 |
| UI-08 | 已实现、部分验证 | 搜索/详情/字段与参数映射/对比确认/来源卡片/系统外部 API/Token 页面；构建、单测、回退 E2E 通过；真实候选并排对比浏览器全流程待供应商凭据 |
| QA-03 | 部分验证 | 性能、SQLite 恢复演练、双库迁移/回归、依赖审计通过；Docker 实机/镜像扫描、真实供应商、独立安全审计未执行 |

FEATURES 每个功能 ID 的实际验收状态已更新。

## 3. 新增功能及模块

- 后端新模块 `app/modules/external/`：`providers.py`、`digikey.py`、`normalize.py`、`schemas.py`、`models.py`、`service.py`、`router.py`。
- 后端 Token：`auth/models.py`（`ApiToken`）、`auth/scopes.py`、`auth/token_service.py`、`auth/token_router.py`；`api/deps.py` 支持 Bearer 与 Scope/RBAC 双层校验；`api/openapi.py` 完善 OpenAPI。
- 数据库：`api_tokens`、`external_data_records` 表与两个查询索引（迁移 `b1e4f7a9c2d3`）。
- 前端：`ExternalCandidateSearch.vue`、`ExternalCompareModal.vue`、`ExternalProviderSettings.vue`、`ApiTokensPanel.vue`、`ApiTokensView.vue`；PartFormView/PartDetailView/SystemView/AppLayout/router/types/endpoints 扩展。
- 测试/脚本：`test_api_tokens.py`、`test_external_api.py`、`test_external_normalize.py`、`test_v1_security.py`、`test_v1_migrations.py`、`test_backup.py` 扩展、`frontend/src/api/__tests__/v1-endpoints.spec.ts`、`frontend/e2e/stable.spec.ts`、`backend/scripts/qa_perf.py`、`backend/scripts/qa_backup_restore.py`。
- 文档：ADR-0004/0005、本报告、V1.0.0 实现状态/实施计划、FEATURES 逐项状态、ROADMAP、README、AGENTS、CHANGELOG、CONTRIBUTING、API/安全/开发/部署/配置/备份/用户指南、mkdocs 导航。

## 4. 已有功能修复及优化

- 修复 20k 物料/5 并发下搜索 p95 超目标：标签匹配先解析为标签 ID；无库存状态筛选时计数不再聚合库存子查询；新增 `parts.status`、`stock_movements.occurred_at` 索引。MPN 搜索 p95 从约 533 ms 降至约 362 ms。
- XLSX 导入增加 ZIP 条目数/解压大小/路径安全检查，读取阶段按行限制，新增最大列数限制。
- 请求体增加解析前大小预检查（413）；新增全局 CSP、COOP、`X-Permitted-Cross-Domain-Policies`、API no-store、HTTPS 下 HSTS。
- 完善 OpenAPI 认证方案、Bearer 支持、ErrorEnvelope、401/403/default 响应与 CSRF 头说明。
- 未发现既有 P0/P1 业务行为回归；对已发布 BOM、库存事务、采购收货、导入导出等保持原语义。

## 5. 外部 Provider 架构及已接入供应商

- 架构见 [ADR-0004](decisions/ADR-0004-external-material-providers.md)：独立模块与统一 Provider 接口（search/detail/normalize）、统一候选模型、凭据仅环境变量/文件、非敏感配置与状态写 `app_settings`、请求在数据库事务外、短期内存缓存/快照、本机限流、有限重试、错误分类与脱敏日志、人工确认与来源追溯。
- 已接入适配器：**DigiKey 官方 Product Search API v4**（OAuth2 client credentials；支持 MPN、供应商 SKU、关键词、制造商过滤、分页与详情查询；不映射价格/币种/成本）。
- 供应商选择状态：开发树实现 DigiKey 适配器；**最终供应商选择、数据使用条款、API 注册/配额确认与生产授权需维护者确认**。未进行未经授权的网页抓取或绕过访问限制。

## 6. 真实供应商 API 验证结果

**未执行（尚未验证）。** 当前环境没有 `PARTSTOW_DIGIKEY_CLIENT_ID` / `PARTSTOW_DIGIKEY_CLIENT_SECRET`，且供应商最终选择需维护者确认。已完成的是不依赖真实凭据的适配层、配置/降级/映射/人工确认后端测试与页面回退 E2E；这些**不能替代** API-02 实网验收，因此 API-02 未标记通过。

已提供可复现的实网验收脚本 `backend/scripts/qa_provider_live.py`：配置真实凭据后运行 `.venv/bin/python scripts/qa_provider_live.py --output ../docs/qa/provider-live-v1.0.0.json`，脚本会按 MPN、供应商 SKU、关键词查询并取一个候选详情，检查字段并生成报告；当前无凭据时退出码 2、状态 `not_configured`，不将 API-02 标记通过。

本次实际运行该脚本（2026-12-18）：退出码 2，报告 [docs/qa/provider-live-v1.0.0.json](qa/provider-live-v1.0.0.json) 为 `status: not_configured`、`passed: false`，因此 API-02 继续保持未验证。

需要的前置条件：
1. 维护者确认最终供应商（DigiKey 或其他合法数据源）及数据使用/缓存/持久化条款；
2. 注册官方 API 应用并提供 Client ID/Secret（建议通过受保护文件或部署 Secret 注入，不能提交到仓库或镜像）；
3. 允许运行环境访问官方 API 域名（如 `https://api.digikey.com`）并确认请求配额；
4. 管理员在“系统管理 → 外部 API”执行连接测试并启用；
5. 按 MPN/SKU 实网查询、核对候选字段/单位映射、执行一次人工确认建档/更新并记录结果、配额与异常。

## 7. API Token 及 Scope 权限设计

- `pst_` + 256 位随机；数据库只存 SHA-256 摘要/前缀/元数据；原始令牌只在创建响应显示一次；每用户最多 100 个未撤销令牌；`last_used_at` 最多每 60 秒更新。
- Scope：`materials:read/write`、`inventory:read/write`、`projects:read/write`、`purchase:read/write`、`attachments:read/write`、`data:import/export`。
- 有效权限 = 用户当前 RBAC ∩ Token Scope；路径族 Scope + `require_permission` 对应 Scope 双层检查；读取也需读取 Scope；未知路径默认拒绝 Token。
- Token 不能访问 `/api-tokens`、`/settings`、`/users`、`/audit-logs`、Provider 配置/测试和认证管理；`system.admin` 不可授予；Token 不能放入 URL。
- 撤销、过期、用户禁用、角色降低下一次请求立即生效；Token 管理和创建/撤销均有审计；Token 本身不出现在列表、审计、日志或错误响应。
- 管理权限：普通用户管理自己的 Token；Admin 可查看/管理其他用户 Token，但 Scope 仍不超过目标用户当前权限；Token 接口只能用 Cookie 会话调用。

## 8. 数据库迁移变化

- 新迁移 `b1e4f7a9c2d3`（`down_revision=f93d81d608cb`）：新增 `api_tokens`、`external_data_records`；新增索引 `ix_parts_status`、`ix_stock_movements_occurred_at`；可降级。
- 双库验证：SQLite/PostgreSQL 空库升级/回退/再升级；真实 V0.1.0 → head；真实 V0.2.0 非空数据 → V1.0.0（保留用户/角色/OIDC 身份、物料/参数、库位/批次/结存/流水、项目/BOM 版本/行、采购需求/订单/收货、附件、设置；新表可写）。
- 从 v0.2.0 升级不需要删除数据库；所有结构变更均有 Alembic migration。

## 9. API 接口变化

- 新增：`/api/v1/api-tokens`、`/api/v1/api-tokens/{id}/revoke`、`/api/v1/external/providers`（GET/PATCH）、`/api/v1/external/providers/{provider}/test`、`/api/v1/external/search`、`/api/v1/external/{provider}/items/{external_id}`、`/api/v1/external/map`、`/api/v1/external/compare`、`/api/v1/external/apply`、`/api/v1/external/parts`。
- 增量字段：物料详情 `external_sources`；`/meta` 增加 `api_scopes`；`/auth/me` 增加可选 `token_scopes`。
- 兼容性：既有 `/parts`、`/inventory`、`/boms`、`/purchase-*`、`/imports`、`/exports` 等契约保持；没有删除/重命名既有接口或字段。外部 Provider 接入不改变本地业务规则。OpenAPI 与实际路由一致并由测试断言。
- 完整示例与错误码见 [api.md](api.md)（含 Token 认证、物料查询/建档、库存、项目/BOM、缺料、采购订单、CSV/XLSX 导出、外部查询）。未提供未实现接口的示例。

## 10. 前端页面变化

- 新建物料页：外部候选查询（Provider/MPN/SKU/关键词/制造商/分页、详情）、候选字段选择、分类参数映射、不可应用原因、凭据/禁用状态回退。
- 物料详情页：外部信息更新入口、查询候选、并排字段/参数对比、关键字段确认、批量选择/预览、单位冲突提示、重复候选提示、外部链接确认添加、来源记录表。
- 系统管理：新增“外部 API”标签（Provider 配置状态/启用/超时/限流/缓存/连接测试/最近错误，不展示密钥）与“API 令牌”标签（Admin 管理模式）。
- 新增 `/tokens` 页面（所有登录用户自助管理自己的 Token）；导航更新；响应式布局在 360px 与桌面 E2E 中验证，无横向溢出。
- 既有 P0/P1 页面未重构业务流；构建与 Workflow E2E 回归通过。

## 11. SQLite 测试结果

- 命令：`cd backend && .venv/bin/pytest -p no:warnings` → **141 passed, 4 skipped**（共 145；跳过为 PostgreSQL 专用迁移/备份测试）。
- 覆盖：全部 P0/P1 回归、Token、外部 Provider/映射/降级、安全加固、v1 迁移与 v0.2.0 非空升级、备份往返、库存并发/幂等/回滚、附件、导入导出、OIDC 测试 IdP。
- SQLite 空库初始化、v0.2.0 非空升级、v1 迁移回退/再升级、备份恢复均通过。

## 12. PostgreSQL 测试结果

- 命令：`cd backend && .venv/bin/pytest --db=postgres -p no:warnings` → **144 passed, 1 skipped**（共 145；跳过为 SQLite 专用备份测试）。
- 使用测试依赖 `pgserver` 嵌入式 PostgreSQL 16.2；覆盖双库业务、权限、迁移（含 v0.2.0 非空升级）、备份恢复、并发与幂等。完整业务与结果与 SQLite 矩阵一致。

## 13. E2E 测试结果

- 环境：真实 SQLite 后端（迁移 head + 本地 Admin），FastAPI 同源提供生产构建前端；Playwright Chromium，`--workers=1`。
- 结果：**10 passed**（`e2e/smoke.spec.ts` 4 项；`e2e/workflow.spec.ts` 桌面 1920×1080 与 360×800 移动端 2 项；`e2e/stable.spec.ts` 4 项）。Stable 覆盖：API Token 创建/一次性显示/Bearer/只读越权/撤销/审计无泄露；Provider 未配置提示+手工建档；系统外部 API 设置与连接测试；360px 页面。Workflow 覆盖完整手工建档→库存→项目→BOM→缺料→采购→收货→领用闭环。
- 缺口：真实供应商凭据下的候选并排对比/应用浏览器流程未执行（后端已自动化覆盖）；该缺口已如实记录，不把回退 E2E 等同于 API-02 验收。外部 API 不可用时的完整业务闭环由 Workflow（手工/本地路径）与外部降级后端测试共同覆盖。

## 14. 安全检查结果

- 已实现并自动化验证：本地 Argon2id 密码/登录节流/会话/CSRF/禁用；OIDC 状态/签名/映射拒绝（测试 IdP）；RBAC 越权拒绝；Token 摘要存储、一次性显示、Scope+RBAC、撤销/过期/禁用/降权、附件与系统接口越权；附件实际字节预览与授权；文件/路径穿越保护；XLSX 归档保护；请求体上限；CSP/安全响应头/HSTS/API no-store/无 CORS 通配；错误与日志不含凭据/令牌；Provider 错误脱敏；OpenAPI 元数据。
- 依赖扫描：`pip-audit -r backend/requirements.lock` 无已知漏洞；`npm audit --omit=dev` 无已知漏洞。前端 devDependencies 审计 8 个已知问题（Vitest/tinypool/@vue/test-utils 等，锁定版本无上游修复，不进入运行镜像），已记录为残余风险。
- 静态安全扫描：`ruff check backend/app --select S --ignore S101,S105,S110,S603` 通过（排除项已在 security.md 说明），并已加入 CI `security` job；本次修复了新增代码中的一处运行时断言检查。
- 未执行：独立安全审计/渗透测试、Docker 镜像 Trivy 扫描（CI 配置但本机无 Docker）、真实 Authelia 回归、真实供应商凭据安全验证。**不声称系统绝对安全或已通过未实际执行的安全审计。**

## 15. 性能测试环境及实际指标

- 环境（实际）：4 vCPU（AMD Ryzen Embedded R2314）、13.6 GB 内存、Linux x86_64、Python 3.12.3、SQLite 3.45.1、uvicorn 单进程、生产构建未涉及的外部延迟排除；使用合成数据，独立临时数据库。**注意：与 PRD 参考的 2 vCPU / 2–4 GB 不同，结果不能直接外推到该配置。**
- 数据：20,000 物料、100,000 库存流水、1,000 结存、10 库位；5 并发读请求，每场景 60 次。
- 结果（p95）：普通分页 136.55 ms、深分页(page 500) 211.38 ms、MPN 搜索 361.81 ms、内部编号搜索 330.77 ms、全局搜索 333.21 ms、制造商筛选 230.86 ms、流水分页 238.73 ms、流水按物料 225.36 ms（目标 ≤500 ms，全部达标；搜索优化前 MPN p95 为 532.85 ms、全局 583.44 ms，已修复并复测）。
- 500 行 CSV 导入：预览 1.89 s + 提交 2.96 s ≈ 4.85–5.01 s（目标 ≤30 s，达标）。
- 并发：并发出库 8/7（库存 10）→ 200/409，剩余 2，无负库存；并发收货 6/6（订单 10）→ 200/409，已收 6，不超收。
- 导出物料 CSV 约 3.26 s（20k 行，参考信息）。
- 完整 JSON：`docs/qa/performance-v1.0.0.json`；脚本：`backend/scripts/qa_perf.py`。

## 16. 备份恢复演练结果

- 方式：真实 `partstow backup create`（SQLite Online Backup API + 附件，tar.gz）→ 全新数据目录 `partstow backup restore`（停写隔离环境）；数据为合成但覆盖 v1.0.0 全业务表。
- SQLite 备份：schema `b1e4f7a9c2d3`、app_version 1.0.0、26,550 字节、创建约 0.77 s；恢复 0.75 s + 验证 0.99 s（观察总耗时 1.74 s）。
- PostgreSQL 备份：同一 schema/版本，使用 `pg_dump` custom format + `pg_restore`，归档 24,304 字节、创建约 1.02 s；恢复 2.85 s + 验证 1.35 s（观察总耗时 4.20 s）。报告见 [docs/qa/backup-restore-postgres-v1.0.0.json](qa/backup-restore-postgres-v1.0.0.json)。
- 核对：30 张表行数一致；管理员/Editor 登录；API Token 恢复后可用；OIDC 身份关联、物料/动态参数、库位/批次/结存/流水、项目/BOM 已发布版本、采购需求/订单/部分收货、附件元数据与字节、系统设置、外部来源记录均通过；恢复后可继续创建物料。19 项检查全部为 true（JSON 中 `passed: true`）。
- PostgreSQL：除双库自动化备份往返测试（`test_backup.py` 在 `--db=postgres` 矩阵）外，已执行独立隔离恢复演练脚本（嵌入式 PostgreSQL 16.2 + pgserver 自带 `pg_dump`/`pg_restore`），19 项核对全部通过。
- 目标与限制：RPO ≤ 24h、RTO ≤ 2h 仍为设计目标，不是测试数据外推的保证值；生产主机演练未执行；数据库归档与应用密钥/OIDC/Provider 凭据需分别备份。

## 17. Docker 构建及运行结果

- `docker compose -f compose.yaml config -q` 与 `compose.postgres.yaml config -q`（临时 `.env`）：**通过**。
- `docker build -t partstow:1.0.0-local .`：**失败/未执行** —— 当前环境访问 Docker socket 被拒绝（`permission denied ... /var/run/docker.sock`）。因此镜像构建、容器启动、入口迁移、健康检查与 Compose 实际运行均**未在本机验证**。
- CI 已配置：单容器构建、两个 Compose 配置校验、容器启动+健康检查+版本检查、Trivy 镜像扫描（CRITICAL/HIGH）。这些 CI 步骤尚未在真实 GitHub Actions 上运行验证。
- Dockerfile 版本/标签、非 root 用户、健康检查、入口迁移保留；Compose 镜像标签 1.0.0，新增 `no-new-privileges` 与 `cap_drop: ALL`。

## 18. 从 v0.2.0 升级至 v1.0.0 的方法

1. 阅读 CHANGELOG 1.0.0 与 [部署文档](deployment.md) 升级章节；确认当前 schema head 为 `f93d81d608cb`。
2. 停止写入/应用容器；用 `partstow backup create --output ...` 生成并校验备份（数据库+附件），另存应用密钥、OIDC client secret、Provider 凭据等不在归档中的配置。
3. 在测试副本上先执行升级验证（SQLite 或 PostgreSQL 均可）。
4. 部署 `1.0.0` 镜像并启动；入口脚本自动执行 `alembic upgrade head`（`f93d81d608cb` → `b1e4f7a9c2d3`）。不要在多个进程同时迁移。
5. 验证健康检查、管理员与 OIDC 登录、物料/参数/库存/流水、项目/BOM 历史版本、采购/收货、附件下载、系统设置；配置外部 Provider 凭据（如需要）并在页面启用/测试；创建并验证一个 API Token。
6. 若失败，停止写入并按备份恢复到 v0.2.0 软件；备份 `app_version` 必须与恢复软件版本一致，跨版本需先恢复旧版本再升级。V1.0.0 不会要求删除已有数据库。
7. 建议升级前在副本上执行 `pytest --db=postgres`/SQLite 回归与 `scripts/qa_backup_restore.py` 类似演练，并核对应用密钥与 Provider 凭据。

## 19. 已知问题及延期事项

- API-02 真实供应商验收未完成（缺维护者确认与合法凭据）；不得由 Mock/契约测试替代。
- Docker 镜像构建/启动/扫描、真实 Authelia 回归、独立安全审计/渗透测试、生产主机恢复演练未执行。
- UI-08 真实供应商候选的浏览器并排对比/应用全流程未做实网 E2E（后端与组件逻辑已验证）。
- 前端 devDependencies 有 8 个已知审计问题（无上游修复，不进入运行镜像）；需持续跟踪升级。
- Provider 缓存/快照/限流与 OAuth Token 缓存为单进程内存实现；多 worker 需重新设计并评估供应商条款。
- 未实现独立采购收货冲销/更正流程；P3 功能（库存预留、通知、多语言、主题、更多供应商、Part-DB/Paperless/Gitea 深度集成等）未纳入；许可证未确定。
- 性能基准硬件（4 vCPU/13.6 GB）与 PRD 参考（2 vCPU/2–4 GB）不同；需在目标环境复测确认。
- 以上延期项**尚未获得维护者批准**，不视为获准延期。

## 20. 是否满足正式发布门禁

**否，尚未满足全部门禁。** 逐项：

| 门禁 | 状态 |
|---|---|
| P0/P1/P2 全部功能验收 | P2 的 API-02 未实网验收、UI-08 真实候选浏览器流程未验证；QA-03 部分验证 → 未全部满足 |
| 至少一个真实供应商 API 授权验证 | **未满足**（无凭据） |
| 外部数据人工确认机制 / 故障降级 | 满足（自动化） |
| API Token 生命周期与 Scope | 满足（自动化+E2E） |
| RBAC/OIDC 安全测试 | RBAC 与 OIDC 测试 IdP 通过；真实 Authelia 本版本未重跑 → 部分 |
| 核心库存、收货原子性/幂等/并发测试 | 满足（双库） |
| SQLite/PostgreSQL 完整业务及迁移测试 | 满足（SQLite 141 passed / PostgreSQL 144 passed；双库 v0.2.0 非空升级） |
| 完整业务 E2E | 满足（手动/本地路径 10 passed）；外部候选真实路径受限 |
| 性能测试已执行并记录 | 满足（目标全部达到；环境与 PRD 参考有差异） |
| 真实格式备份恢复演练 | SQLite 与 PostgreSQL 隔离演练满足；生产主机演练未做 |
| 响应式界面 | 满足（桌面/360px E2E） |
| 依赖/镜像安全扫描 | 依赖审计满足（dev 残余已记录）；镜像扫描**未在本机执行** |
| 前端构建 / Docker 构建 / 容器健康检查 | 前端构建满足；Docker 构建/运行**未执行** |
| API/OpenAPI 文档、用户/运维文档 | 已更新；`mkdocs build --strict` 通过 |
| 版本与 CHANGELOG | 已更新为 1.0.0；已创建并推送 tag `v1.0.0`；镜像/Release 未发布 |
| 已知问题与未执行项记录 | 已如实记录 |

**结论**：P0～P2 功能代码、迁移、自动化测试、性能与 SQLite/PostgreSQL 恢复演练、前端构建/单测/E2E 和文档已完成；维护者已明确指示提交、推送并创建 tag `v1.0.0`，这些操作已完成。但真实供应商 API 授权验收、Docker 实机验证/镜像扫描、真实 Authelia 回归、独立安全审计与许可证等发布门禁尚未关闭；**在补齐或维护者明确批准并记录延期项前，不发布 Docker 镜像或 Release 产物**。本版本发布说明见仓库根目录 `RELEASE_NOTES_v1.0.0.md`。
