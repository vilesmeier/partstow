# PartStow V1.2.0 实现状态

日期：2026-12-19　基线：`v1.1.0`（tag `v1.1.0`）　版本：`1.2.0`　状态：已提交并推送 `main` 并创建/推送 tag `v1.2.0`；**未发布镜像/Release**

> 需求文件 `docs/PartStow-v1.2.0-Requirements.md` 已由维护者提供并保存在仓库中，本版本按该文件的功能清单 BOM-01～BOM-14、UI-10、QA-05 实施。该文件为验收口径基线；此前因需求文件缺失而整理的推导性范围已全部替换。

## 1. 范围与结论

已实现并验证 BOM-01～BOM-14、UI-10、QA-05：

- BOM-01 档案、工程属性、项目关联与复制复用。
- BOM-02 明细编辑、批量操作、位号及 DNP（含启用状态、来源字段、修订并发）。
- BOM-03 子 BOM 引用、树形展示及版本锁定（子版本升级评估、父级引用）。
- BOM-04 递归展开、数量聚合、循环/深度/节点/时间限制及异常校验。
- BOM-05 版本复制、发布前校验、发布、归档及变更记录。
- BOM-06 版本对比、变更明细及用量/缺料影响提示（含跨 BOM 对比）。
- BOM-07 EDA 导入模板、字段映射、工作表与编码选择。
- BOM-08 结构化匹配、供应商渠道匹配、重复位号检查、追加/更新/替换策略与导入对比。
- BOM-09 物料、子 BOM 与项目的反向引用查询。
- BOM-10 单根、多根、多项目备料计划分析、重叠确认及树形/聚合视图数据。
- BOM-11 多来源需求追踪、合并与采购转化（含计划签名去重）。
- BOM-12 原始、层级、展开、聚合、缺料与版本差异导出。
- BOM-13 AI 变更/缺料/导入摘要与 BOM 物料智能建档入口；复用现有 AI Provider、比较与候选能力。
- BOM-14 MCP 只读工具、REST API、Webhook 事件与 Token Scope 兼容。
- UI-10 BOM 编辑、树形结构、差异、缺料、导入与备料分析体验。
- QA-05 双数据库、历史兼容、递归展开及业务回归。

本实现未扩展到完整 ERP、MRP、生产工单、价格/成本、条码/二维码或标签打印。

## 2. 数据模型与迁移

- Alembic head：`9e4c2a7b1f63`（`down_revision = d5f8a2c9e1b7`），文件 `backend/migrations/versions/9e4c2a7b1f63_v1_2_0_bom_engineering.py`。
- `boms`：新增 `description`、`bom_type`（pcb/board/module/system/generic）、`design_revision`、`pcb_revision`、`git_url`、`eda_url`、`doc_url`、`maintainer_id`、`created_by`、`status`（active/archived）与相应检查约束、外键和索引。
- `bom_versions`：新增 `note`、`previous_version_id`、`design_revision`、`doc_url`、`revision`（非空默认 1，检查 `>= 1`）与索引。
- `bom_items`：新增 `dnp`、`enabled`、`note`、`raw_description`、`source`、`line_no`、`origin_item_id`、`raw_supplier`、`raw_supplier_sku`、`child_bom_version_id`、`child_snapshot_json`；新增明细类型/位号/源行号检查、外键和索引。迁移为既有 `bom_items` 回填 `origin_item_id = id`，保持稳定明细身份。
- 新表 `import_templates`：`import_type + name` 唯一，保存自定义 BOM 字段映射；内置 Altium/KiCad/PartStow/通用模板由服务内置定义，不依赖数据库种子。
- 迁移未改写既有列语义或清空旧数据；v1.1.0 非空数据升级与回退测试在 SQLite、PostgreSQL 均通过，保留用户/角色/OIDC 身份、物料/参数、库存、项目/BOM、采购/收货、附件、设置、API Token、外部来源、AI/Webhook 记录。回退会删除 v1.2 新增列/表；生产回退前必须备份。

## 3. 后端实现

| 模块 | 改动 |
|---|---|
| `project/matching.py` | 位号范围展开与自然排序、DNP/Fitted 解析、固定精度数量解析；BOM 精确匹配优先级：内部编号、制造商 + MPN、已确认供应商 SKU；封装冲突、型号歧义、缺制造商时不自动绑定；子 BOM 计数单位校验；`MAX_BOM_DEPTH=32`、树节点/展开节点/时间限制 |
| `project/models.py` | BOM 工程属性与状态、BOM 版本前序与修订、明细启用/来源/原始供应商/稳定身份、`ImportTemplate` 模板表 |
| `project/schemas.py` | 新请求/响应 Schema：BOM 元数据、复制、归档、版本校验、树、子版本升级；差异影响、父级引用与采购申请；子 BOM Where-used；多根计划请求/结果；物料 Where-used 过滤；岗位/批次库存与齐套标记 |
| `project/service.py` | BOM 全局列表与工程属性维护、复制/归档/恢复；版本创建/复制（保留历史快照与稳定身份）/发布前校验/发布/归档；单行与批量明细编辑、启用、DNP、来源字段、修订并发校验；版本差异（稳定身份、位号、语义匹配；跨 BOM；需求影响）；多级树（固定子版本、节点上限、问题清单）；子 BOM Where-used（直接/间接、旧版本、父级过滤）；子 BOM 升级候选与差异摘要；Where-used 的 BOM 类型/版本范围/引用范围过滤 |
| `project/shortage.py` | 多级递归展开、固定精度 Decimal 计算、DNP/停用排除、库存批次/库位、齐套标记、根乘数、节点/时间上限告警、待处理原因与来源路径；多根计划合并（库存/在途全局只计一次、根计划重叠检测与确认） |
| `project/router.py`、`api/router.py` | 新端点：`GET/POST/PATCH /boms...` 元数据/复制/归档/Where-used、`/bom-versions/{id}/validation|tree|subassembly-upgrades`、`GET /parts/{id}/where-used` 过滤、`POST /shortage-plans/analyze`；差异 `planned_quantity` |
| `import_export/fields.py`、`service.py`、`templates.py` | 内置/自定义 BOM 模板；工作表选择；CSV 编码；更多 BOM 字段与别名；追加/更新/替换策略；增量差异（新增/更新/删除/未变/冲突/错误）；供应商 SKU 与封装冲突匹配；重复文件处理；预览后版本修订并发校验（`bom_version_conflict`）；提交结果记录删除行数 |
| `import_export/export_service.py`、`router.py` | 原始 BOM 增强列；`bom-hierarchy`、`bom-exploded`（有效叶子及累计需求）、`bom-aggregate`、`bom-diff`；缺料/Where-used/采购来源导出；公式注入保护；导出均记录版本、计划数量与计算时间（适用时） |
| `purchase/service.py`、`router.py` | 多根计划转采购申请：每物料按计划签名生成一条，记录全部根计划/来源路径/根乘数；同一计划重复提交被拒；保留单根缺料转化去重口径与合并逻辑 |
| `ai/schemas.py`、`bom.py`、`service.py`、`router.py` | 版本变更、缺料、导入错误摘要（只读、确认后发送、Schema 校验）；BOM 未匹配行智能建档入口复用现有 AI 任务；`bom_diff` 与 AI 搜索/比较能力继续复用 |
| `mcp/server.py` | 只读工具：`compare_bom_versions`、`get_bom_tree`、`explode_bom`、`get_bom_usage`、`analyze_bom_plan`；既有 `get_bom`、`analyze_shortage`、`get_part_usage` 复用增强服务；新增树和父级引用 Resource 模板；保持 Scope/审计/只读限制 |
| `webhook/events.py` | 继续使用 `bom.version.created`、`bom.version.archived`、`bom.items.changed`、`bom.published` 等 BOM 事件，复用事务型 Outbox |
| `auth/scopes.py` | 新导出资源 Scope 映射；只读的备料分析 POST 使用 `projects:read`；导入模板使用 `data:import`；AI 摘要按项目/导入读取 Scope；MCP 仍按工具 Scope 与当前 Token 权限校验 |

权限：新写接口使用 `bom.write`/`purchase.write`；读接口沿用登录权限与 Token Scope；导出仍为 `data:export` + 领域读取 Scope。已发布/归档 BOM 版本不可原地修改，后端在服务层拒绝，不依赖前端隐藏按钮。

## 4. 前端实现

- 新增 `BomListView.vue`：跨项目搜索、类型/状态/项目筛选、版本/子 BOM 依赖/父级引用计数、复制与打开。
- 新增 `BomPlanView.vue`：多根计划添加/移除/数量、重叠确认、聚合需求、树形视图、待处理/排除行、实时/预计缺口、采购转化与重复计划提示。
- 新增 `BomCopyModal.vue`、`BomTreePanel.vue`、`BomWhereUsedPanel.vue`、`BomValidationPanel.vue`、`BomUpgradePanel.vue`。
- `BomDetailView.vue`：BOM 工程信息、编辑/归档/恢复；版本元数据与前序版本、设计版本、文档；发布前校验、树、父级引用、子版本升级、BOM 导出卡、AI 摘要按钮；明细表的状态/停用/来源/供应商/备注/快照/警告；单行编辑和批量编辑新增启用、描述、供应商、料号、来源、行号、备注、修订并发。
- `BomBatchEditModal.vue`：批量修改启用、DNP、原始描述/供应商/料号、备注、来源行号，并携带 `expected_revision`。
- `BomDiffModal.vue`：计划数量输入、用量/缺料影响、父级引用与采购申请、差异 CSV/XLSX 导出、AI 变更摘要（确认后调用）。
- `BomShortagePanel.vue`：齐套情况、批次分布、DNP/停用排除标签、AI 缺料摘要（确认后调用）。
- `PartWhereUsedPanel.vue`：BOM 类型、版本范围、引用范围过滤与当前/停用状态显示。
- `PartFormView.vue` / `AiPartCandidatePanel.vue`：支持从 BOM 未匹配行带入型号、描述、封装、供应商料号进入智能建档。
- `ImportsView.vue`：内置/自定义模板选择与保存/删除、追加/更新/替换策略、工作表与编码选择、匹配/未匹配/冲突/错误统计、增量差异与移出/未变明细、行级更新匹配/变更字段、重复文件/版本并发提示、提交结果删除行数。
- `PurchaseView.vue`：采购申请详情的根计划、来源路径、根乘数与原始来源数据。
- `ProjectDetailView.vue`：BOM 类型/状态/当前版本、依赖引用/版本总览与复制入口。
- `AppLayout.vue` / `router/index.ts`：新增 BOM 列表与备料分析导航/路由。
- `api/types.ts`、`api/endpoints.ts`、`utils/format.ts`、`utils/workflow.ts`：同步 API 契约、WBS 新字段与导入行解析/标签。

## 5. 验证结果

### 5.1 后端

| 项目 | 结果 |
|---|---|
| `ruff check app tests scripts` | 通过（All checks passed） |
| `ruff format --check app tests scripts` | 通过（格式化后 170 files already formatted；最后一次格式化未改变语义） |
| SQLite 全量 `pytest -q` | 通过；收集 182 项，仅 PostgreSQL 专属迁移/备份测试跳过，无失败 |
| PostgreSQL 全量 `pytest -q --db=postgres` | 通过；收集 182 项，仅 SQLite 专属备份测试跳过，无失败 |
| 新增 `tests/test_bom_v12_requirements.py` | 4 项端到端测试通过：BOM 工程信息/校验/树/子 BOM Where-used/升级/复制归档；多根计划/重叠/停用/DNP/批次/采购转化；模板/工作表/编码/供应商 SKU/封装冲突/追加更新替换/版本并发；导出/AI 摘要/MCP 新工具 |
| 既有 BOM/缺料/导入/导出/MCP 测试 | 已按真实需求更新断言并通过（快照保留、跨 BOM 差异、层级/展开导出拆分、22 个 MCP 工具、8 个 Resource） |
| 迁移测试 | `test_migrations.py`（head `9e4c2a7b1f63`）；`test_v1_migrations.py` 验证 v1.1.0 非空库升级/回退、BOM/明细/版本新增列、`import_templates`、旧明细 `origin_item_id` 回填及默认值，SQLite/PostgreSQL 均覆盖 |

### 5.2 前端

| 项目 | 结果 |
|---|---|
| `npx vue-tsc --noEmit` | 通过 |
| `npm test`（Vitest） | 7 个文件、59 项通过（含新增端点/数据解析断言） |
| `npm run build` | 通过（生产构建成功） |
| Playwright `npx playwright test --list` | 现有 4 个 spec、11 项可发现；未新增 v1.2 浏览器 spec |
| Playwright 实际运行 | **未执行**：Chromium 下载在环境中不可完成；无浏览器二进制。需在目标环境补验 360px/桌面交互与 BOM 新页面 |

### 5.3 备份恢复与部署

| 项目 | 结果 |
|---|---|
| SQLite 备份恢复演练 | 2026-12-19 重新执行，20/20 检查通过；含工程属性/版本字段/原始供应商字段/稳定身份/DNP/位号恢复；报告见 [qa/backup-restore-v1.2.0.json](qa/backup-restore-v1.2.0.json) |
| PostgreSQL 备份恢复演练 | 2026-12-19 重新执行，20/20 检查通过；报告见 [qa/backup-restore-postgres-v1.2.0.json](qa/backup-restore-postgres-v1.2.0.json) |
| `docker compose config -q`（SQLite 与 PostgreSQL，临时 `.env`） | 两个配置均通过 |
| Docker 镜像构建/容器启动/数据卷升级 | **未执行**：当前用户无法访问 `/var/run/docker.sock`（permission denied，无 sudo/root 权限）；Compose 配置已更新为 `partstow:1.2.0`，需在目标环境补验 |

### 5.4 未执行/限制

- Docker 镜像构建、容器启动、v1.1.0 数据卷升级、健康检查：容器守护进程不可用。
- 浏览器 E2E：无 Chromium 二进制；v1.2 页面未做浏览器端到端验证（现有 v1.1/v1.0 spec 也未在本次执行）。
- 真实 AI Provider、供应商 API、外部 Webhook 接收端、Authelia、目标 MCP 客户端与独立安全审计：凭据/目标环境未提供；AI 摘要使用 Mock Provider 验证契约，真实模型质量未验收。
- 性能基准与大规模多级 BOM/Where-used 压力测试未重跑；多级限制 32 层、树/展开节点及计算时间限制、单行位号 500 个。

## 6. 升级方法

1. 先备份当前 v1.1.0 数据（`partstow backup create --output ...`，同时备份附件/数据目录）；确认备份可恢复。
2. 停止写入并升级代码/镜像到 `1.2.0`（`compose.yaml`/`compose.postgres.yaml` 镜像标签已更新）。
3. 启动应用（入口自动执行 `alembic upgrade head`）或在应用环境手动执行 `alembic upgrade head`，目标 head `9e4c2a7b1f63`。
4. 验证：`GET /api/v1/meta` 返回 version `1.2.0`；既有项目/BOM 可读、已发布版本内容未变；建议在测试实例执行一次缺料/树/Where-used/版本差异与备份恢复演练。
5. 如需回退：停止写入，使用 v1.1.0 备份恢复（当前恢复 CLI 要求 `app_version` 一致，不能直接用 1.2.0 软件恢复 1.1.0 归档；应使用对应版本软件先恢复再升级）。v1.2 新字段/数据会在回退中丢失。
6. 导入模板为内置 + 自定义；自定义模板随数据库备份迁移；V1.2.0 不删除已有 BOM/版本数据，不自动迁移旧 BOM 明细的 `origin_item_id` 之外的身份信息。

## 7. 已知问题与剩余事项

- 原始需求文件已提供，功能 ID 与本文件一致；后续需求变更需维护者确认。
- Docker 实机、浏览器 E2E、真实外部服务与独立安全审计未完成，不得据此宣称正式发布验收通过。
- DNP 以整行为单位（不支持同一行部分位号 DNP）；子 BOM 行仅计数单位（不做子装配单位换算）；多级深度上限 32；节点/时间上限为固定配置；版本差异采用确定性启发式匹配，极端拆分行可能显示为多条新增/删除。
- 导入模板删除为不可恢复的配置删除；删除前应确认已无团队模板依赖。
- 计划合并的重叠确认是显式人工确认；确认后可能重复计算需求，界面与服务端保留告警。
- 已提交并推送 `main` 并创建/推送 tag `v1.2.0`；未发布镜像/Release；正式发布待维护者另行授权。

## 8. 相关文档

[需求基线](PartStow-v1.2.0-Requirements.md)、[验收报告](acceptance-v1.2.0.md)、[架构](ARCHITECTURE.md)、[ADR-0008](decisions/ADR-0008-bom-engineering.md)、[API](api.md)、[用户指南](user-guide.md)、[部署](deployment.md)、[备份](backup.md)、[开发指南](development.md)。
