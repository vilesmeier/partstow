<!--
发布记录（如实标注未验证项）：
- Release title：PartStow v1.0.0 — Stable
- Tag：v1.0.0
- 版本：1.0.0（Semantic Versioning）
- 本仓库已按维护者指示提交、推送代码并创建/推送 v1.0.0 tag；
  未发布 Docker 镜像/GHCR/GitHub Release/Gitea Release。
- 真实供应商凭据验收（API-02）、Docker 实机构建/启动/镜像扫描、真实 Authelia
  回归、独立安全审计与生产主机恢复演练在打 tag 时仍未执行，详见下方
  "已知限制与未验证项"。正式分发镜像或创建 Release 前请先补齐或明确批准延期。
- 许可证仍待项目所有者确定，本版本未新增/LICENSE。
-->

# PartStow v1.0.0 — Stable

**发布日期：** 2026-12-18  
**版本：** 1.0.0（Semantic Versioning）  
**Git tag：** `v1.0.0`（已创建并推送）  
**发布说明：** 代码已提交并推送到主分支；本版本 **未发布** Docker 镜像或 Release 产物。

PartStow v1.0.0 是首个 Stable 版本。在 V0.1.0 Foundation 与 V0.2.0 Workflow 的基础上，完成全部已确认的 P2 功能与稳定版本发布准备工作：外部物料 Provider 适配层、首个供应商适配器、人工确认与来源追溯、外部 API 故障降级、API Token 与 Scope、响应式前端页面、双数据库迁移、性能基准、SQLite 与 PostgreSQL 完整恢复演练、安全加固及文档更新。

## 本版本重点

### 外部物料 API（API-01～04）

- 独立 `external` 模块与统一 Provider 接口（`search()` / `detail()` / `normalize()`），统一候选物料模型，支持 MPN、供应商 SKU、关键词、制造商筛选与分页。
- DigiKey 官方 Product Search API v4 适配器（OAuth2 client credentials）；适配器与受控 HTTP 契约测试已完成，真实凭据联网验收待维护者提供授权后执行（详见“已知限制”）。
- 技术参数保守标准化：仅在十进制数值与单位明确时换算；`mOhm`/`MOhm`、`H`/`h` 等歧义不自动换算；不匹配或不兼容的参数不可应用；不自动创建或覆盖参数模板。
- 候选与本地物料的字段/参数并排对比、逐字段人工确认、空值不覆盖、关键字段显式确认、重复物料提示、revision 并发冲突保护。
- 来源追溯写入 `external_data_records` 并记录审计：Provider、外部 ID、来源 URL、查询/应用时间、操作者、动作、应用字段；不保存价格、币种、成本或供应商原始载荷。
- 故障降级覆盖未配置、禁用、认证失败、超时、DNS/网络错误、HTTP 429、5xx、响应格式异常、空结果和字段缺失；外部不可用时本地建档/编辑/库存/BOM/采购/导入导出不受影响。
- Provider 凭据只从服务端环境变量或受保护密钥文件读取，不进入数据库、日志、API 响应、前端或镜像；管理员可在界面配置启用、超时、限流、缓存并执行连接测试。

### API Token 与 Scope（SYS-10）

- `api_tokens`：`pst_` 前缀 + 256 位随机令牌，数据库仅保存 SHA-256 摘要、展示前缀和元数据；原始令牌只在创建时显示一次。
- 创建、列表、撤销、过期时间、最近使用时间、状态；撤销/过期/用户禁用或降权后下一次请求立即生效。
- Scope：`materials:read/write`、`inventory:read/write`、`projects:read/write`、`purchase:read/write`、`attachments:read/write`、`data:import/export`。
- 权限 = 用户当前 RBAC ∩ Token Scope；路径族 Scope + 权限对应 Scope 双层强制；导出另需被导出资源的读取 Scope；仪表盘需要四个领域读取 Scope。
- Token 不能访问系统管理、用户、审计、Token 管理或 Provider 配置接口；`system.admin` 不可授予；不得放入 URL；Token 请求不依赖 CSRF。
- 管理页面与自助 `/tokens` 页面、Scope 选择、有效期、创建后一次性复制、撤销、调用示例；创建/撤销写审计；Token 不写入日志或错误响应。

### 前端页面（UI-08）

- 新建物料页：外部候选查询、详情、字段选择、分类参数映射与不可应用原因、Provider 未配置/禁用回退。
- 物料详情页：外部信息对比/更新、关键字段确认、单位冲突提示、更新预览、重复候选提示、外部链接确认添加、来源记录。
- 系统管理：外部 API 配置/连接测试、API 令牌管理；独立“API 令牌”页面；360px～桌面响应式布局。

### 安全加固

- 全局 CSP、`X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`、COOP、HSTS（HTTPS）、API `Cache-Control: no-store`；未启用 CORS 通配。
- 请求体大小预检查；XLSX 归档条目数/解压大小/路径穿越检查；导入行/列限制；附件实际字节预览与授权继续生效。
- OpenAPI 完善 SessionAuth/BearerAuth、统一错误信封、401/403/default 响应、CSRF 头说明与外部/Token 接口契约。
- 依赖审计与静态安全扫描：`pip-audit` 无已知漏洞；前端生产依赖 `npm audit --omit=dev` 无已知漏洞；Ruff S 安全规则扫描（排除项已记录）通过并加入 CI。
- 前端 devDependencies 存在 8 个已知审计问题（当前锁定版本无上游修复，不进入运行镜像），详见 `docs/security.md`。

### 数据库与兼容性

- Alembic 迁移 `b1e4f7a9c2d3`（从 `f93d81d608cb` 升级）：新增 `api_tokens`、`external_data_records` 表，新增 `parts.status`、`stock_movements.occurred_at` 索引；支持降级。
- SQLite 与 PostgreSQL 空库升级/回退/再升级、V0.1.0 非空数据升级、V0.2.0 非空数据升级到 V1.0.0 全部通过；升级保留用户、角色、OIDC 身份关联、物料、参数、库位、批次、结存、流水、项目/BOM 历史版本、采购需求/订单/收货、附件与系统设置。
- 既有 REST API 契约保持兼容；新增 `/api/v1/api-tokens`、`/api/v1/external/*` 等接口；物料详情增量字段 `external_sources`；`/meta` 增加 `api_scopes`。
- 查询/搜索优化：物料列表计数不再聚合库存子查询、标签匹配预解析、新增索引；20,000 物料/5 并发下 MPN 搜索 p95 约 362 ms。

## 升级说明

- **先备份再升级。** 停止写入后执行 `partstow backup create --output ...`，并将归档及不在归档中的配置（会话密钥、OIDC Client Secret、外部 Provider 凭据）妥善保存。
- 部署 1.0.0 镜像/代码后，容器入口会自动执行 `alembic upgrade head`（`f93d81d608cb` → `b1e4f7a9c2d3`）；不要同时运行多个执行迁移的进程。
- 升级后验证健康检查、管理员/OIDC 登录、物料/动态参数、库存结存与流水、项目/BOM 历史版本、采购/收货、附件下载与系统设置；按需配置外部 Provider 凭据并通过页面连接测试；创建并验证一个 API Token。
- 回滚：停止写入并使用对应旧版本软件恢复升级前备份；`partstow backup restore` 要求备份 `app_version` 与恢复软件版本一致。
- 新安装没有默认账号/密码，创建本地管理员：`docker compose exec partstow partstow admin create admin`（容器入口会先完成迁移）。
- 未发布正式容器镜像；本仓库 `compose.yaml`/`compose.postgres.yaml` 使用本地标签 `partstow:1.0.0`。如自行构建，可使用 `docker build -t partstow:1.0.0 .`（需目标环境具备 Docker 权限）。
- 外部 Provider 配置示例（仅变量名，不要在仓库、镜像或前端保存真实凭据）：

  ```bash
  PARTSTOW_DIGIKEY_CLIENT_ID=...
  PARTSTOW_DIGIKEY_CLIENT_SECRET_FILE=/run/secrets/digikey_client_secret
  # 可选调优：PARTSTOW_EXTERNAL_API_REQUEST_TIMEOUT_SECONDS=15 等
  ```

## 验证摘要（本次实际执行）

| 项目 | 结果 |
|---|---|
| 后端 Ruff 检查/格式 | 通过 |
| 后端测试（SQLite） | **141 passed, 4 skipped**（共 145；跳过为 PostgreSQL 专用迁移/备份测试） |
| 后端测试（PostgreSQL 16.2） | **144 passed, 1 skipped**（共 145；跳过为 SQLite 专用备份测试） |
| 迁移 | SQLite/PostgreSQL 空库升级/回退/再升级、V0.1.0 与 V0.2.0 非空数据升级到 `b1e4f7a9c2d3` 通过 |
| 前端构建 | `npm run build`（`vue-tsc --noEmit` + Vite）通过 |
| 前端单元测试 | 7 个文件、**57 passed** |
| 浏览器 E2E | **10 passed（46.2s）**：smoke 4、Workflow 桌面/360px 2、Stable 4（Token、Provider 回退、系统外部 API、移动端） |
| 性能（QA-03） | 20,000 物料/100,000 流水/5 并发：普通分页 p95 136.55 ms、MPN 搜索 361.81 ms、全局搜索 333.21 ms、流水分页 238.73 ms；500 行 CSV 导入约 5.01 s；并发出库/收货无负库存/无超收 |
| 备份恢复（SQLite） | 真实 `partstow backup create/restore` 隔离演练，19 项核对全部通过（归档 26,550 字节，恢复+验证约 1.74 s） |
| 备份恢复（PostgreSQL） | 使用 pg_dump/pg_restore 隔离演练，19 项核对全部通过（归档 24,304 字节，恢复+验证约 4.20 s） |
| 依赖与静态安全扫描 | `pip-audit` 无已知漏洞；`npm audit --omit=dev` 无已知漏洞；Ruff S 规则扫描通过 |
| 文档与配置 | `mkdocs build --strict` 通过；两份 Compose 通过 `docker compose config -q` |
| 真实供应商验收脚本 | 已提供 `backend/scripts/qa_provider_live.py`；当前无凭据，运行结果为退出码 2、`not_configured`、`passed: false`（**未通过 API-02 实网验收**） |

详细证据与未执行项见 `docs/acceptance-v1.0.0.md`、`docs/implementation-status.md`、`docs/qa/`。

## 已知限制与未验证项（发布时状态）

- **API-02 未完成实网验收**：缺少维护者确认的最终供应商/数据条款及合法 DigiKey API 凭据；受控 HTTP 契约测试与候选/降级/人工确认测试通过，但不能替代真实供应商验收。获得凭据后请运行 `backend/scripts/qa_provider_live.py` 记录结果。
- **Docker 未实机验证**：当前开发环境无 Docker socket 权限，镜像构建、容器启动/入口迁移/健康检查、Compose 业务运行与镜像漏洞扫描未在本机执行；`docker compose config -q` 通过，CI 已配置构建、容器健康检查、Compose 校验与 Trivy 扫描，但尚未在真实 Actions 上运行验证。
- **真实 Authelia 回归**：本版本未重跑真实 Authelia 4.39.28（V0.1.0 历史记录存在独立 TLS 实例验证）；Docker/OpenResty/1Panel 生产拓扑组合未联调。
- **独立安全审计/渗透测试**：未执行；不应将自动化测试与静态扫描理解为完整安全审计。
- **生产主机恢复演练**：未执行；SQLite/PostgreSQL 恢复演练使用合成小数据集与隔离环境，不代表生产数据量与硬件下的 RPO/RTO；RPO ≤ 24h、RTO ≤ 2h 仍为设计目标而非保证值。
- **性能环境差异**：实测环境为 4 vCPU / 13.6 GB，与 PRD 参考的 2 vCPU / 2–4 GB 不同，需在目标环境复测。
- **UI-08 真实候选浏览器路径**：真实供应商候选的并排对比/应用浏览器全流程待凭据验证；后端对比/应用与构建、回退界面 E2E 已覆盖。
- **前端 devDependencies**：8 个已知审计问题（Vitest/tinypool 等测试工具链，锁定版本无上游修复，不进入运行镜像）。
- **功能边界**：未实现独立采购收货冲销/更正；P3（库存预留、通知、多语言、主题、更多供应商、Part-DB/Paperless/Gitea 深度集成等）未纳入；不记录采购价格/金额/币种/成本，不实现条码/二维码/扫码/标签打印、ERP/MRP/生产工单。
- **许可证**：仍待项目所有者确定，仓库没有正式 LICENSE 文件；未擅自选定许可证。
- **发布产物**：已按维护者指示提交、推送并创建/推送 `v1.0.0` tag；**未发布 Docker 镜像、GitHub/Gitea Release 或其他分发产物**。正式分发前需补齐上述门禁或获得维护者明确批准的延期记录。

## 相关文档

- `CHANGELOG.md`：完整变更记录
- `docs/acceptance-v1.0.0.md`：20 项交付报告、逐项验证结果与发布门禁
- `docs/implementation-status.md`：V1.0.0 实现状态与验证基线
- `docs/FEATURES.md`、`docs/ROADMAP.md`：功能验收状态与版本路线
- `docs/api.md`、`docs/security.md`：REST API（含 Token/Provider）与安全控制
- `docs/deployment.md`、`docs/configuration.md`、`docs/backup.md`：部署、配置、升级与备份恢复
- `docs/user-guide.md`：用户操作指南
- `docs/decisions/ADR-0004-external-material-providers.md`、`ADR-0005-api-tokens-and-scopes.md`：V1.0.0 实现决策
- `docs/qa/`：性能、SQLite/PostgreSQL 备份恢复、真实 Provider 验收状态报告

---

**完整变更：** `v0.2.0...v1.0.0`  
**问题与反馈：** 请在仓库 Issues 中提交
