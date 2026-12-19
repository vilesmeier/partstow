# PartStow v1.2.0 — BOM Engineering Release Notes

| 属性 | 内容 |
|---|---|
| 版本 | `1.2.0` |
| 功能提交 | `02e64d9`（`feat(release): implement PartStow v1.2.0 BOM engineering`） |
| 基线 | tag `v1.1.0` |
| 数据库迁移 | `d5f8a2c9e1b7` → `9e4c2a7b1f63` |
| 日期 | 2026-12-19 |
| 提交/推送状态 | 已提交并推送 `main` |
| Tag / 发布状态 | **已创建并推送 tag `v1.2.0`；未发布 Docker 镜像或 Release 产物** |

> 本发布说明对应已提交并推送的 v1.2.0 代码与文档。功能按 [V1.2.0 需求文件](docs/PartStow-v1.2.0-Requirements.md) 的 BOM-01～BOM-14、UI-10、QA-05 实现。Docker 实机、浏览器 E2E、真实 AI/供应商/Webhook/Authelia 与独立安全审计仍未验证；自动化测试通过不等同于正式生产发布验收。

## 1. 版本亮点

- **BOM 工程档案与明细**：BOM 类型、描述、设计/PCB 版本、代码/EDA/文档链接、维护人、状态；跨项目 BOM 列表搜索/筛选与复制；单行/批量编辑、位号范围、DNP/停用、原始描述/供应商/料号/来源/行号、稳定明细身份与修订并发保护。
- **多级 BOM 与版本生命周期**：固定子 BOM 版本、发布/复制快照、树形接口、循环/深度/锁定/单位校验；版本前序/设计版本/文档/修订号、发布前校验、跨 BOM 版本差异与用量/缺料影响、发布/归档/BOM 归档恢复、子 BOM 升级候选与父级引用。
- **EDA 导入增强**：Altium/KiCad/PartStow/通用内置模板与自定义映射模板；XLSX 工作表与 CSV 编码；内部编号/制造商+MPN/供应商 SKU 匹配、封装冲突与歧义保护；追加/更新/替换策略、增量差异预览、重复文件与版本并发拒绝。
- **反向引用与备料分析**：物料与子 BOM Where-used、直接/间接、当前/历史版本、BOM 类型与引用范围过滤；单根/多根/跨项目计划合并、根计划重叠确认、库存/在途全局只计一次、聚合/树形视图、批次/库位、齐套、待处理/排除与结果筛选。
- **采购协同**：单根缺料转化与多根计划转化；记录全部根计划、路径、根乘数、原始行与分配关系；重复计划按签名拒绝，合并口径与历史记录保持兼容。
- **导出**：原始、层级、展开、聚合、缺料、版本差异、Where-used 与采购来源 CSV/XLSX；明确版本/制作数量/计算时间；实际用料默认排除 DNP/停用；公式注入保护。
- **AI/MCP/Webhook**：AI 版本差异/缺料/导入摘要（确认发送、只读、Schema 校验）与 BOM 未匹配行智能建档入口；MCP 新增树/展开/差异/父级/多根计划只读工具与 Resource；Webhook BOM 事件继续事务型 Outbox。
- **前端与体验**：BOM 列表、备料分析页、树、校验、父级引用、子版本升级、复制、差异/影响、缺料、导入模板/增量与采购来源追溯界面。
- **迁移与兼容**：迁移 `9e4c2a7b1f63` 扩展 BOM 工程字段、版本字段、明细字段并新增 `import_templates`；保留 v1.1.0 数据与发布快照；无新增环境变量或运行时依赖。

## 2. 功能验收摘要

| 功能 | 状态 |
|---|---|
| BOM-01 | 已实现并验证：工程属性/状态/列表、复制 BOM（保留快照与稳定身份）、归档/恢复 |
| BOM-02 | 已实现并验证：单行/批量原子编辑、位号范围/唯一性、DNP/停用、来源字段、修订并发 |
| BOM-03 | 已实现并验证：固定子版本树、锁定/循环/深度校验、发布快照、父级引用、升级候选/差异摘要 |
| BOM-04 | 已实现并验证：多级递归/固定精度/聚合、DNP/停用排除、批次/库位、齐套、节点/时间上限报告 |
| BOM-05 | 已实现并验证：版本前序/设计版本/文档、发布前校验、发布/归档锁定、BOM 归档/恢复 |
| BOM-06 | 已实现并验证：版本差异与用量/缺料影响、跨 BOM、父级引用、采购申请影响 |
| BOM-07 | 已实现并验证：内置/自定义模板、工作表/编码、字段映射与更多原始字段 |
| BOM-08 | 已实现并验证：精确匹配/供应商 SKU/封装冲突、追加/更新/替换、增量差异、重复文件/版本并发 |
| BOM-09 | 已实现并验证：物料与子 BOM Where-used、版本/类型/引用范围过滤、当前/旧版本、路径、导出 |
| BOM-10 | 已实现并验证：单根/多根/跨项目备料分析、重叠确认、库存只计一次、聚合/树形、批次/齐套、筛选 |
| BOM-11 | 已实现并验证：计划来源追踪、采购转化、计划签名去重、合并/分配口径回归 |
| BOM-12 | 已实现并验证：原始/层级/展开/聚合/缺料/差异/采购来源导出、制作数量、DNP/停用排除、公式安全 |
| BOM-13 | 已实现并验证（Mock Provider 契约）：差异/缺料/导入摘要、BOM 智能建档入口；真实模型质量待外部验收 |
| BOM-14 | 已实现并验证：MCP 22 个只读工具/8 个 Resource 模板、REST 端点、Webhook BOM 事件、Scope/审计 |
| UI-10 | 已实现：BOM 列表/备料分析/树/差异/导入/校验/升级/采购来源界面；前端测试与生产构建通过；浏览器 E2E 未执行 |
| QA-05 | 部分验证：双数据库全量测试、v1.1.0 非空升级/回退、Ruff/格式、前端测试/构建、最终 schema 备份恢复、Compose 配置；Docker 实机与浏览器 E2E 未执行 |

## 3. 验证结果

| 检查 | 结果 |
|---|---|
| 后端 SQLite | 182 tests collected；通过（PostgreSQL 专属测试按设计跳过） |
| 后端 PostgreSQL | 182 tests collected；通过（SQLite 专属测试按设计跳过） |
| 后端静态检查 | `ruff check` 通过；`ruff format --check` 通过（170 files already formatted） |
| v1.1.0 非空库升级/回退 | SQLite 与 PostgreSQL 均通过；head `9e4c2a7b1f63`，覆盖新增列、`import_templates`、默认值与 `origin_item_id` 回填 |
| 前端 | 7 files / 59 tests passed；`vue-tsc --noEmit` 通过；`npm run build` 通过 |
| 备份恢复演练 | SQLite、PostgreSQL 各 20/20 检查通过；报告已按最终 schema 重新生成 |
| MCP | 22 个只读工具、8 个 Resource 模板；官方 MCP Python SDK 客户端真实 HTTP 端到端测试通过 |
| Compose | `docker compose -f compose.yaml config -q` 与 `compose.postgres.yaml` 均通过（临时环境变量） |
| Docker/E2E | **未执行**：Docker socket 无权限；环境无 Chromium 二进制 |

详细证据与未执行项见 [V1.2.0 实现状态](docs/implementation-status-v1.2.0.md)、[V1.2.0 验收报告](docs/acceptance-v1.2.0.md) 与 [QA 备份恢复报告](docs/qa/backup-restore-v1.2.0.json)。

## 4. 从 v1.1.0 升级

1. 停止写入，使用 v1.1.0 软件生成并校验备份；同时备份附件/数据目录。不要用 v1.2.0 软件直接恢复 v1.1.0 归档。
2. 部署 v1.2.0 代码/镜像（`compose.yaml`/`compose.postgres.yaml` 的本地镜像标签均为 `partstow:1.2.0`），启动时由既有入口自动迁移；或手动执行 `alembic upgrade head`，目标 head `9e4c2a7b1f63`（`down_revision=d5f8a2c9e1b7`）。
3. 启动后验证：`GET /api/v1/meta` 返回 `1.2.0`；原有项目/BOM/版本/库存/采购/附件可访问；已发布版本内容未改变。
4. 建议在测试实例抽查：BOM 工程信息与复制、BOM 树/校验、导入模板与增量策略、版本差异、多根备料分析、采购计划转化、导出与 Where-used。
5. 回退建议：停止写入，使用升级前 v1.1.0 备份与 v1.1.0 软件恢复，再按版本流程升级；本次迁移没有新增环境变量、外部依赖或强制后台服务。

兼容性提示：

- `GET /exports/bom-exploded` 现表示“有效叶子行与累计需求”并要求 `planned_quantity`；需要原逐层导出的调用方改用 `GET /exports/bom-hierarchy`。
- 版本差异允许跨 BOM，并返回 `base_bom_*`/`other_bom_*` 与影响信息。
- MCP 的 `get_bom_diff` 已更名为 `compare_bom_versions`；工具总数为 22、Resource 模板为 8 个。

## 5. 已知限制与未验证项

- **Docker 实机未验证**：镜像构建、容器启动、健康检查、v1.1.0 数据卷升级与生产拓扑尚未执行；当前环境无法访问 Docker 守护进程。
- **浏览器 E2E 未执行**：环境缺少 Chromium；v1.2 页面仅通过类型检查、单元测试与生产构建，未做真实浏览器端到端验证。
- **真实外部服务未验收**：真实 AI Provider 模型质量、真实供应商 API、Webhook 接收端、Authelia 与目标 MCP 客户端、独立安全审计均需在目标环境补验。
- **业务边界**：DNP 以整行为单位；位号单行上限 500；子 BOM 行按计数单位处理；多级深度上限 32；树/展开节点与计算时间限制；计划根数上限 20。
- **备份演练范围**：使用合成数据，不等同于生产规模恢复；生产发布前需在目标主机重跑并归档报告。
- **发布状态**：已创建并推送 tag `v1.2.0`，未发布 Docker 镜像或 Release 产物；镜像/Release 发布需维护者另行确认。

## 6. 相关文档

- [V1.2.0 需求文件](docs/PartStow-v1.2.0-Requirements.md)
- [V1.2.0 实现状态](docs/implementation-status-v1.2.0.md)
- [V1.2.0 验收报告](docs/acceptance-v1.2.0.md)
- [API 文档](docs/api.md)、[用户指南](docs/user-guide.md)、[架构](docs/ARCHITECTURE.md)、[安全](docs/security.md)
- [部署与升级](docs/deployment.md)、[备份与恢复](docs/backup.md)、[开发指南](docs/development.md)、[配置参考](docs/configuration.md)
- [ADR-0008](docs/decisions/ADR-0008-bom-engineering.md)、[CHANGELOG](CHANGELOG.md)
