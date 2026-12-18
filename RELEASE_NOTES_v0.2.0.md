<!--
GitHub Release 发布参考（渲染时隐藏）：
- Release title：PartStow v0.2.0 — Workflow
- Tag：v0.2.0
- 发布类型：正式版本（不要勾选 "Set as a pre-release"，否则不会更新 :latest）
- 发布后确认 Actions "Build and publish Docker image" 成功，镜像为
  ghcr.io/<owner>/<repo>:v0.2.0 与 :latest（路径由 GitHub 仓库自动转小写）
- 发布前请先确认 docs/implementation-status.md 第 6 节的发布门禁已完成
-->

# PartStow v0.2.0 — Workflow

**发布日期：** 2026-12-18  
**版本：** 0.2.0（Semantic Versioning）  
**Git tag：** `v0.2.0`

PartStow V0.2.0 在 V0.1.0 Foundation 基础上完成 **Workflow** 阶段：把项目、版本化 BOM、缺料分析、采购需求与订单、分批收货、项目领用和库存流水串成闭环。继续采用单容器、同源前后端、SQLite 默认 / PostgreSQL 可选、本地附件和原生 OIDC + RBAC。

## 新增功能

### 项目与版本化 BOM

- 项目档案：项目编号、负责人、代码/EDA/资料链接、归档与恢复；一个项目可维护多个 BOM。
- BOM 版本：草稿 → 发布 → 归档、版本复制；发布时写入物料身份与有效参数快照，已发布版本只读，修改通过新版本完成。
- BOM 行：位号、原始字段、独立数量精度与单位；按内部编号及“制造商 + MPN”精确匹配，保留候选与未匹配行，支持人工确认。
- BOM CSV/XLSX 导入：Altium/EDA 常见字段别名、字段映射、目标草稿版本、重复位号/非法数量/单位待处理校验。

### 缺料分析与采购需求

- 缺料分析：计划制作数量、按物料聚合单台需求、正常可用量、在途量、实时/预计缺料、库存位置与未处理 pending 行；缺料是时点快照，不预留库存。
- 缺料转采购需求：支持实时/预计口径、确认数量、项目/BOM 版本/计划数量/原始行快照来源、来源去重，取消后可显式重新生成。
- 采购需求：手工、缺料、低库存三种来源；数量修改、确认、取消；低库存生成返回创建/跳过结果。
- 合并预览：按物料重新汇总源需求，共享可用库存与在途量只抵扣一次，按比例分配并展示合并前后与未覆盖量。

### 采购订单与分批收货

- 采购订单：手工草稿、合并预览后直接生成已下单订单；供应商、订单行、渠道、取消、部分关闭、带审计原因的数量调整；不记录价格、金额、币种和成本。
- 分批收货：同一请求支持多订单行、多批次、多库位与验收结果；合格、隔离、拒收；拒收不产生库存。
- 库存联动：有效收货累计、超量拒绝、关闭后拒绝；收货、订单状态、批次、结存、流水、审计与幂等记录同事务；`Idempotency-Key` 重放与并发保护，失败整体回滚。
- 所有库存写入继续经过 Inventory Service；通用库存冲销拒绝带采购收货关联的流水。

### 库存、替代料与附件

- 库存出库可关联项目与 BOM 版本，服务端校验项目状态与 BOM 归属；流水、筛选和冲销保留项目/BOM/收货关联。
- 物料定向替代关系与备注，禁止自关联与重复；替代料不自动计入原物料库存。
- 附件按实际文件字节识别 PNG/JPEG/GIF/WebP/BMP/PDF 后安全内联预览；其他内容和主动内容不内联；预览响应带 `nosniff`、受限 CSP 与私有缓存策略。
- 物料详情补充在途、项目引用与采购历史；仪表盘补充项目、在途、待处理 BOM 行、待确认采购需求、待收货订单等摘要。

### 导出、权限与界面

- BOM、缺料、采购需求、采购订单支持 CSV/XLSX 导出，并保留公式注入保护。
- 新增 `bom.write` 与 `purchase.write` 权限：Admin/Editor 可维护 BOM 和采购，Operator/Viewer 对 BOM/采购只读；Operator 保留库存写入并可执行项目领用。
- 新增项目、项目详情、BOM 详情、采购需求/订单、采购订单详情页面，以及合并预览、收货、调整、替代料、附件预览、项目领用选择和扩展仪表盘；桌面与 360px 移动端可操作。
- 数据库迁移 `f93d81d608cb`：从 V0.1.0 schema `372e7769954c` 新增项目、BOM、采购需求/订单、分配、收货等表，并扩展替代料与库存流水关联。

## 升级说明

- **先备份再升级。** 停止写入后使用 `partstow backup create` 生成并校验备份，并将备份复制出容器或数据卷。
- 应用启动时由容器入口自动执行 `alembic upgrade head`；迁移会保留 V0.1.0 数据。不要同时运行多个执行迁移的应用进程。
- 备份恢复版本要求：当前 `partstow backup restore` 要求备份的 `app_version` 与当前软件一致。需要回滚到 V0.1.0 时，请先用 V0.1.0 软件恢复升级前备份，再重新升级。
- 升级后检查角色权限，确认 Admin/Editor 拥有 `bom.write`、`purchase.write`，Operator 仍可执行项目领用，Viewer/Operator 对 BOM/采购只读。
- 本地 Compose 的开发镜像标签为 `partstow:0.2.0-dev`。GitHub Release 发布后，`Build and publish Docker image` workflow 会推送正式镜像 `ghcr.io/<owner>/<repo>:v0.2.0`，正式版同时更新 `:latest`；使用预构建镜像时请按部署文档替换 Compose 中的镜像地址。
- 新安装仍需先创建本地管理员，系统没有默认账号或密码：

  ```bash
  docker compose up -d
  docker compose exec partstow partstow admin create admin
  ```

完整部署、反向代理、配置和备份恢复说明见仓库 `docs/deployment.md`、`docs/configuration.md`、`docs/backup.md`；API 变化见 `docs/api.md`。

## 验证摘要

| 项目 | 结果 |
|---|---|
| 后端静态检查 | `ruff check app tests`、`ruff format --check app tests` 通过 |
| 后端测试（SQLite） | 收集 109 个测试，106 passed、3 skipped |
| 后端测试（PostgreSQL 16.2） | 108 passed、1 skipped |
| 前端构建 | `npm run build` 通过 |
| 前端单元测试 | 6 个测试文件，52 passed |
| 浏览器 E2E | 6 passed；覆盖桌面 1920×1080 与移动 360×800 的完整 Workflow 流程 |
| 迁移与备份 | V0.1.0 非空数据升级、V0.2.0 新表数据恢复在 SQLite 与 PostgreSQL 均通过 |
| 文档与配置 | `mkdocs build --strict` 通过；两份 Compose 使用临时环境变量执行 `docker compose config -q` 通过 |

以上为当前发布记录中已执行的自动化验证；未执行项见下方。

## 已知限制与未验证项

- 当前开发环境无法访问 Docker 守护进程，Docker 镜像构建、Compose 启动、真实反向代理组合与生产主机恢复演练尚未执行；GitHub Release → GHCR 发布 workflow 尚未在真实 GitHub 环境运行验证。
- 尚未执行独立安全审计/渗透测试、依赖与镜像漏洞扫描，以及 PRD N-01～N-09 正式性能压测；生产 RPO/RTO 仍是目标而非实测结果。
- 独立采购收货冲销/更正流程尚未实现；通用库存冲销会拒绝带采购收货关联的流水。
- 浏览器 E2E 未逐项覆盖替代料面板、附件预览弹窗、低库存生成和审计调整；这些路径已有后端集成测试以及前端构建/单元测试证据。
- 本版本不包含采购价格/金额/币种/成本、条码/二维码/扫码/标签打印、ERP/MRP/工单、库存预留、通知、外部物料 API、API Token、国际化和第三方深度集成。
- 开源许可证仍待项目所有者确定，仓库当前没有正式 `LICENSE` 文件。

## 相关文档

- `CHANGELOG.md`：完整变更记录与历史版本
- `docs/implementation-status.md`：V0.2.0 实现状态、测试证据与发布判断
- `docs/ROADMAP.md`：版本路线与发布门禁
- `docs/user-guide.md`：用户操作指南
- `docs/api.md`：REST API 变化
- `docs/deployment.md`、`docs/configuration.md`、`docs/backup.md`：部署、配置与备份恢复
- `docs/decisions/ADR-0003-v0.2.0-workflow.md`：V0.2.0 实现决策

---

**完整变更：** `v0.1.0...v0.2.0`  
**问题与反馈：** 请在仓库 Issues 中提交
