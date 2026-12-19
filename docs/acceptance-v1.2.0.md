# PartStow V1.2.0 验收报告

日期：2026-12-19　基线：tag `v1.1.0`　版本：`1.2.0`（开发树）　迁移 head：`9e4c2a7b1f63`

> 结论：V1.2.0 开发树按已提供的 [需求文件](PartStow-v1.2.0-Requirements.md) 完成 BOM-01～BOM-14、UI-10、QA-05 的后端、前端、迁移、双数据库自动化、静态检查与文档；**已提交并推送 `main` 并创建/推送 tag `v1.2.0`；未发布镜像/Release**。Docker 守护进程在开发环境不可访问，镜像构建/容器启动/数据卷升级未执行；浏览器 E2E 因无 Chromium 二进制未执行；真实外部服务、真实 AI 模型质量与独立安全审计未完成。

## 1. 功能验收状态

| ID | 状态 | 证据/说明 |
|---|---|---|
| BOM-01 | 通过（开发树） | BOM 类型/工程属性/链接/维护人/状态、全局列表筛选、归档/恢复、复制 BOM（独立 BOM + 草稿版本，保留快照与稳定身份）；`test_bom_v12_requirements.py::test_bom_metadata_validation_tree_subusage_upgrade_copy_archive`；SQLite/PostgreSQL 回归 |
| BOM-02 | 通过（开发树） | 单行与批量原子编辑、最终状态位号唯一、`R1-R3` 范围、DNP、启用/停用、原始描述/供应商/料号/来源/行号、`expected_revision` 并发冲突；`test_bom_engineering.py` 与 v1.2 新测试覆盖 |
| BOM-03 | 通过（开发树） | 子版本仅已发布/归档可引用、自引用/循环/草稿拒绝；固定子版本树、节点/深度限制与问题清单；发布/复制快照；子 BOM 父级引用与升级候选；`test_bom_v12_requirements.py` |
| BOM-04 | 通过（开发树） | 多级递归、固定精度 Decimal、需求聚合、DNP/停用排除、缺口/在途/批次、待处理原因、来源路径、根乘数、节点/时间限制；单根与多根计划；`test_shortage.py`、`test_bom_engineering.py`、v1.2 计划测试 |
| BOM-05 | 通过（开发树） | 版本创建/复制/前序版本/设计版本/文档/修订号；发布前校验；发布、归档与 BOM 归档/恢复；发布后锁定与快照；既有版本与 v1.2 测试 |
| BOM-06 | 通过（开发树） | 版本对比（稳定身份→位号→语义匹配）、跨 BOM 支持、新增/删除/变更/未变、关联字段、计划数量用量影响、父级引用、采购申请、缺口变化；差异导出/AI/MCP；v1.2 测试与 `test_bom_engineering.py` |
| BOM-07 | 通过（开发树） | 内置 Altium/KiCad/PartStow/通用模板、自定义模板保存/删除、CSV 编码、XLSX 工作表选择、字段映射与更多原始字段；`test_bom_v12_requirements.py` 与 `test_bom_import.py` |
| BOM-08 | 通过（开发树） | 内部编号/制造商+MPN/供应商 SKU 唯一匹配、封装冲突与歧义不自动绑定、重复位号/重复行、追加/更新/替换策略、预览增量差异与淘汰/未变明细、重复文件与版本并发拒绝；v1.2 测试 |
| BOM-09 | 通过（开发树） | 物料 Where-used 直接/间接、BOM 类型/版本范围/引用范围、状态、分页与导出；子 BOM 级父级引用、旧版引用筛选、当前版本标记、路径；v1.2 与 `test_bom_engineering.py` |
| BOM-10 | 通过（开发树） | 同项目/跨项目多根计划合并、根计划重叠 `409 bom_plan_overlap` 与二次确认、库存/在途全局只计一次、聚合需求、批次/库位、齐套标记、待处理/排除、树形数据；v1.2 计划测试 |
| BOM-11 | 通过（开发树） | 单根缺料转化与多根计划转化；每物料按计划签名去重；来源记录全部根计划/路径/根乘数/原始行；合并逻辑与已分配口径回归；v1.2 与 `test_purchase.py` |
| BOM-12 | 通过（开发树） | 原始 BOM、层级、展开（有效叶子+累计需求）、聚合、缺料、版本差异及采购需求 CSV/XLSX；计划数量/计算时间/版本明确；DNP 默认排除；公式注入保护；v1.2 与 `test_workflow_exports.py` |
| BOM-13 | 通过（开发树，Mock Provider 契约） | AI 版本差异摘要、缺料摘要、导入错误摘要（只读、发送前确认、Schema 校验）；BOM 未匹配行带入原始数据进入既有 AI 智能建档入口；AI 搜索 `bom_diff` 与既有比较能力复用；真实模型质量/凭据未验收 |
| BOM-14 | 通过（开发树） | 只读 MCP 工具 `compare_bom_versions`、`get_bom_tree`、`explode_bom`、`get_bom_usage`、`analyze_bom_plan` 与既有工具/新 Resource；REST 新端点；Webhook BOM 事件复用 Outbox；Token Scope/审计/只读限制；`test_mcp.py`、官方 MCP 客户端与 v1.2 测试 |
| UI-10 | 部分验证 | 新 BOM 列表、备料分析页与树/父级/校验/升级/复制/差异/缺料/导入/采购来源界面已实现；`vue-tsc`、59 项 Vitest、生产构建通过；浏览器 E2E 未执行（Chromium 不可用） |
| QA-05 | 部分验证 | SQLite/PostgreSQL 全量 182 项通过（仅对方专属测试跳过）、v1.1.0 非空升级/回退、Ruff/格式、前端测试/类型/构建、最终 schema 的备份恢复演练、Compose 配置校验通过；Docker 实机与浏览器 E2E 未执行 |

## 2. 需求验收矩阵

| 场景 | 结果 | 证据 |
|---|---|---|
| 复制已发布 BOM / 复制版本 / 发布后不可原地修改 | 通过 | `test_bom_v12_requirements.py`：复制 BOM 保留快照与稳定身份、独立草稿；既有 `bom_version_locked` 测试 |
| 版本发布前校验、发布、归档与 BOM 归档/恢复 | 通过 | 空版本 `bom_version_empty`；BOM 归档后创建版本 `bom_archived`；恢复后可继续操作 |
| 子 BOM 新版本发布后父 BOM 固定旧版本 | 通过 | 树/升级候选/父级引用验证固定 `child_bom_version_id`；旧版本引用标记 `outdated` |
| A → B → A 循环 | 通过 | 既有 `child_bom_cycle`；递归深度/循环待处理与树问题清单 |
| 两条路径引用同一子 BOM 需求累计 | 通过 | 多级缺料来源路径/根乘数、多根计划来源与合计 |
| 不同 PCB 均有 R1 不误判全局冲突 | 通过 | 位号唯一性限定在 BOM 版本内；Where-used 按路径区分 |
| 位号范围、DNP、停用、未匹配 | 通过 | 位号展开/重复/反向范围；DNP/停用排除；待处理行不视为零 |
| 固定精度、单位换算、子 BOM 计数单位 | 通过 | Decimal/固定精度数量测试、`unit_incompatible`/`quantity_precision`、子 BOM 计数单位检查 |
| 缺料汇总只读库存与在途 | 通过 | 实时/预计缺口、采购在途、库存批次、不自动占用的测试 |
| 多根/跨项目计划与重叠确认 | 通过 | 库存只计一次、需求相加；`bom_plan_overlap` 与 `confirm_overlap=true`；重叠告警 |
| 多根计划采购转化与重复计划 | 通过 | 生成一条/物料，来源含全部根与路径；重复提交 `purchase_request_exists` |
| 导入模板/工作表/编码/增量策略 | 通过 | 模板 CRUD、XLSX 选表、GB18030、追加/更新/替换、重复文件、版本并发 |
| 导入精确匹配/供应商 SKU/封装冲突/歧义 | 通过 | 匹配优先级、`package_mismatch`、`ambiguous_supplier_sku`、候选不自动确认；替代 AI/比较复用 |
| Where-used 物料与子 BOM、过滤/分页/导出 | 通过 | 直接/间接、BOM 类型/版本/引用范围、当前版本/旧版本、导出 |
| 导出原始/层级/展开/聚合/差异/缺料/采购 | 通过 | CSV/XLSX 内容、计划数量、DNP 排除、公式注入保护；v1.2 与旧测试 |
| AI 摘要与智能建档入口 | 通过（Mock） | `bom-diff-summary`/`bom-shortage-summary`/`import-summary` 请求确认与 Schema；PartForm 带入 BOM 原始数据；真实 Provider 未验收 |
| MCP 只读工具/资源与 Scope | 通过 | 22 个工具、8 个 Resource、Tool 只读注解、Token Scope 与审计回归；官方 MCP 客户端端到端 |
| Webhook BOM 事件/Outbox | 通过 | 既有 BOM 事件与 Outbox 集成测试；无凭据真实接收端未验证 |
| v1.1.0 非空数据升级/回退 | 通过 | SQLite/PostgreSQL：旧用户/物料/库存/BOM/采购/附件/设置/Token/外部/AI/Webhook 数据保留；新列默认值、`origin_item_id` 回填、`import_templates`；可回退 |
| 权限/Scope | 通过 | 现有 RBAC/Token 测试回归；BOM 写/采购写/导入模板/只读分析 Scope 新映射；越权 403 |
| 前端 | 部分验证 | 59 项 Vitest、`vue-tsc`、构建通过；E2E 未执行 |
| Docker/Compose | 部分验证 | `docker compose config -q` 通过；镜像构建/启动/卷升级因 socket 无权限未执行 |
| 备份恢复 | 通过（已有演练报告） | SQLite/PostgreSQL v1.2 报告；见 [qa 备份恢复](qa/backup-restore-v1.2.0.json) |

## 3. 实际测试输出摘要

- 后端静态检查：`ruff check app tests scripts` → All checks passed。
- 格式检查：`ruff format --check app tests scripts` → 通过（170 files already formatted）。
- SQLite：`pytest -q` → 182 tests collected；通过（仅 PostgreSQL 专属测试跳过）。
- PostgreSQL：`pytest -q --db=postgres` → 182 tests collected；通过（仅 SQLite 专属测试跳过）。
- 新增 v1.2 测试：`tests/test_bom_v12_requirements.py` → 4 项通过。
- 前端：`npx vue-tsc --noEmit` 通过；`npm test` → 7 files / 59 tests passed；`npm run build` 成功。
- 备份恢复：2026-12-19 重新执行，SQLite/PostgreSQL 各 20 项检查通过（schema `9e4c2a7b1f63`、app_version 1.2.0，含工程属性、版本说明/设计版本/文档、原始供应商字段、稳定身份、DNP/位号恢复）；报告见 [SQLite](qa/backup-restore-v1.2.0.json)、[PostgreSQL](qa/backup-restore-postgres-v1.2.0.json)。
- Compose：`docker compose -f compose.yaml config -q` 与 `docker compose -f compose.postgres.yaml config -q` 通过（临时 `.env`）。
- Playwright：`npx playwright test --list` 可发现现有 11 项；因无 Chromium 二进制未执行。

## 4. 未完成/未验证项

1. Docker 镜像构建、容器启动、健康检查、v1.1.0 数据卷升级：开发环境 `/var/run/docker.sock` 权限拒绝（无 root/sudo）；目标环境必须补验并记录。
2. 浏览器 E2E/响应式新页面：无 Playwright Chromium；需在可下载/已安装浏览器环境补齐 BOM 列表、树、差异、多根计划、导入模板等用例并执行。
3. 真实 AI Provider、真实供应商 API、真实 Webhook 接收端、真实 Authelia 与目标 MCP 客户端、独立安全审计/渗透测试：凭据/目标环境未提供。
4. 性能/大规模多级 BOM、多根计划与 Where-used 压力测试：未重跑；仅执行功能、边界与迁移测试。

## 5. 发布门禁

- **不将本次开发树标记为正式发布验收通过**；已按授权提交并推送 `main` 并创建/推送 tag `v1.2.0`；不发布 Docker 镜像或 Release。
- 提交、推送与 tag 已完成；需在目标环境完成 Docker、浏览器 E2E、真实外部集成与安全审计后，再决定镜像与 Release 发布。
- 详细实现、升级步骤与已知问题见 [V1.2.0 实现状态](implementation-status-v1.2.0.md)；历史见 [V1.1.0 验收报告](acceptance-v1.1.0.md) 与 [V1.0.0 验收报告](acceptance-v1.0.0.md)。
