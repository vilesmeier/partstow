# PartStow

**From Parts to Projects.**

A lightweight, self-hosted parts inventory, BOM, and procurement management system for electronics engineers and research teams.

PartStow 是面向电子硬件研发、电力电子、嵌入式系统及小型科研团队的轻量级、自托管物料管理系统。目标是把技术参数、物料库存、项目 BOM、缺料分析、采购和收货入库联系起来，而不引入完整 ERP 的复杂性。

> **当前状态：V1.2.0 BOM Engineering 已实现（版本号 1.2.0，基于 tag `v1.1.0`）；已提交并推送 `main` 并创建/推送 tag `v1.2.0`；未发布 Docker 镜像/Release。** 在 v1.1.0 基础上按 [V1.2.0 需求文件](docs/PartStow-v1.2.0-Requirements.md) 新增 BOM 工程属性与复制、明细编辑/批量/位号/DNP、多级 BOM/固定子版本/树、递归展开与限制、版本生命周期/复制/归档、版本差异/影响、EDA 模板与增量导入、物料与子 BOM Where-used、多根备料分析、采购来源协同、多形态导出，以及 AI 摘要、MCP 只读工具和 Webhook 协同。范围、验收和已知问题以 [V1.2.0 需求文件](docs/PartStow-v1.2.0-Requirements.md)、[V1.2.0 实现状态](docs/implementation-status-v1.2.0.md)、[V1.2.0 验收报告](docs/acceptance-v1.2.0.md) 为准；历史 v1.1.0 记录见 [V1.1.0 验收报告](docs/acceptance-v1.1.0.md)。

## V1.2.0 新增能力

- **BOM 工程档案与复制**：BOM 类型、描述、设计/PCB 版本、代码/EDA/文档链接、维护人与 active/archived 状态；跨项目 BOM 列表搜索/筛选；复制为独立 BOM 和草稿版本并保留历史快照与稳定明细身份；归档/恢复。
- **明细编辑、批量、位号与 DNP**：单行与批量原子编辑、位号范围展开、DNP/停用、原始描述/供应商/料号/来源/行号、稳定 `origin_item_id`、发布后锁定与 `expected_revision` 并发保护。
- **多级 BOM 与树**：固定子 BOM 版本、发布/复制快照、草稿/循环/深度/计数单位校验；多级树接口提供节点数、最大深度、问题清单与截断标记；子 BOM 父级引用与升级候选/差异摘要。
- **递归展开与限制**：固定精度数量、需求聚合、DNP/停用排除、来源路径/根乘数、库存批次、齐套标记；循环/缺失/超深/节点/时间限制明确进入待处理或问题清单。
- **版本生命周期与差异**：前序版本、设计版本、文档、修订号；发布前校验；发布/归档；跨 BOM 差异、字段级变化、计划数量用量/缺料影响、父级引用与采购申请。
- **EDA 导入**：Altium/KiCad/PartStow/通用内置模板与自定义映射模板；XLSX 工作表、CSV 编码；供应商 SKU 匹配、封装冲突与歧义保护；追加/更新/替换策略、重复文件与版本并发处理、增量差异预览。
- **Where-used 与备料分析**：物料直接/间接引用及筛选/分页/导出；子 BOM 父级/旧版本/当前版本查询；单根、多根、跨项目备料计划合并、重叠确认、库存只计一次与采购转化。
- **导出与 AI/MCP/Webhook**：原始/层级/展开/聚合/缺料/差异/采购来源导出；AI 版本差异/缺料/导入摘要与 BOM 智能建档入口；MCP 树/展开/差异/父级/多根计划只读工具（22 个 Tools、8 个 Resource 模板）；Webhook BOM 事件继续事务型 Outbox。
- **质量与迁移**：Alembic head `9e4c2a7b1f63`（从 `d5f8a2c9e1b7` 升级）；SQLite/PostgreSQL 各 182 项测试通过，v1.1.0 非空升级/回退、Ruff、前端类型检查、59 项 Vitest、生产构建与 Compose 配置校验通过；Docker 实机、浏览器 E2E 与真实外部服务因环境限制未执行。

## V1.1.0 新增能力

- **MCP Server（只读）**：`/mcp` Streamable HTTP，使用现有 API Token 的自定义 Bearer 与 Scope/RBAC/审计；v1.1.0 初始提供 17 个只读 Tools、5 个 Resource 模板和 5 个科研工作流 Prompts；默认关闭，可运行时启停；不提供写工具、任意 SQL、文件或命令访问。
- **Webhook**：系统管理中的订阅管理、事件筛选、HMAC-SHA256 签名、数据库 Outbox、异步 Worker、有限指数退避、手工重发、投递历史和测试投递；支持物料、库存/低库存阈值、BOM 发布和采购生命周期事件；SSRF 协议/端口/地址/重定向防护与受控内网白名单。
- **AI 智能建档**：MPN/SKU/描述/Datasheet 输入，AI 生成分类、字段、参数和重复候选预览；逐字段/逐参数差异展示，人工确认后走现有物料创建/更新服务并记录 AI 来源。
- **Datasheet 解析**：本地 PDF 文本层提取（不执行 PDF 脚本），AI 提取带页码/证据、min/typ/max、条件、资格和变体冲突标记的参数候选；需人工确认/编辑/拒绝后应用，未映射/未知单位/变体冲突不静默写入。
- **自然语言搜索**：AI 只将查询解析为受控结构化条件，由现有物料/项目/BOM 缺料/采购/物料使用服务执行真实查询；拒绝未知字段、未知参数/单位和未授权目标，不接受 SQL。
- **器件比较**：无需 AI 的确定性比较（参数定义/单位对齐、库存、测试条件、目标条件）；不同类型材料/缺失值/测试条件不一致明确标注；可选 AI 摘要基于计算结果生成。
- **系统管理 UI**：AI 配置、MCP、Webhook 标签页；物料列表/详情/新建编辑页的 AI 与 Datasheet 审核入口；独立 AI 搜索和器件比较页面。
- **质量与运维**：新 Alembic head `d5f8a2c9e1b7`；SQLite/PostgreSQL 全套测试与 v1.0.0 非空库升级；官方 MCP Python SDK 客户端端到端测试；AI Output Schema/单位规范化/提示注入边界/审核与来源记录测试；依赖锁定 `mcp==1.30.0`、`pypdf==7.4.1`。

## V0.1.0 基础能力

- 本地管理员（无默认账号/密码）与 Argon2id 密码；服务端会话、CSRF、登录节流、账号禁用。
- 原生 OIDC Authorization Code + PKCE（测试 IdP 自动化及真实 Authelia 4.39.28 登录/退出/映射验证）、显式 group→role 映射、禁用/撤销与会话管理。
- Admin / Editor / Operator / Viewer 角色与后端 RBAC。
- 结构化日志、审计日志、统一错误体与请求 ID、健康检查。
- 分类树、参数模板（文本/数值/布尔/枚举）、子分类继承与兼容覆盖、单位族换算、范围筛选。
- 物料档案、内部编号自动生成、MPN+制造商查重候选、标签、封装、多个供应商渠道、批量编辑。
- 制造商与供应商独立维护、状态与引用保护。
- 库位树（正常/隔离）、批次档案、多库位结存。
- 手工入库、出库、移库、盘点调整、冲销；固定精度整数记账、条件更新、幂等键、事务回滚与并发保护。
- 最低库存/缺货状态、批次/库位/操作者/时间流水过滤。
- 本地附件上传/授权下载/删除、外部链接、大小与扩展名校验。
- CSV/XLSX 物料与期初库存导入：字段映射（创建模式含分类参数 `param:<key>`）、预览、错误/重复提示、明确更新策略、选定行提交、任务记录。
- 物料、库存、流水 CSV/XLSX 导出；全局搜索、组合筛选、分页/排序。
- Vue 3 + TypeScript 响应式 Web UI：登录、仪表盘、物料、目录、分类/参数、库位、库存操作、附件、导入、系统管理。
- SQLite 与 PostgreSQL 双库迁移、集成、并发、权限、OIDC、备份恢复测试。
- `partstow backup create|restore`（SQLite/PostgreSQL）与运维文档。

## V0.2.0 新增能力

- 项目档案、负责人、代码/EDA/资料链接、归档/恢复；项目下多个 BOM。
- BOM 草稿/发布/归档、版本复制、行位号/原始字段/独立精度单位、发布快照和人工匹配；已发布版本只读。
- BOM CSV/XLSX 导入（Altium/EDA 常见列名）、字段映射、内部编号及制造商+MPN 精确匹配、候选与未匹配保留、重复位号/数量校验。
- 缺料分析：计划数量、单台聚合、正常可用量、在途、实时/预计缺料、库存位置、待处理行；不预留库存。
- 缺料转采购需求：实时/预计口径、确认数量、来源与计算时点、重复来源保护；取消后可显式重新生成。
- 采购需求手工/缺料/低库存来源、确认与取消；合并预览重新计算共享库存与在途并生成比例分配。
- 采购订单草稿、确认、取消、关闭未收部分、带原因的数量调整；分行、渠道与供应；不记录价格、金额、币种和成本。
- 分批收货：合格/隔离/拒收、多订单行/批次/库位/验收结果、超量拒绝、关闭后拒绝；库存联动、幂等键、并发保护和事务回滚；拒收不产生库存。
- 库存出库可选关联项目和 BOM 版本；流水增加项目/BOM/收货关联与过滤；冲销复制关联并拒绝采购收货流水。
- 物料定向替代关系与备注（不自动计入库存）；附件按实际字节识别图片/PDF 安全预览；采购历史、在途、待收和项目引用可在物料/仪表盘查看。
- BOM、缺料、采购需求、采购订单 CSV/XLSX 导出（公式注入保护）；新增 `bom.write`/`purchase.write` 权限并保持 Operator/Viewer 对 BOM/采购只读。
- 新增项目/BOM、采购需求/订单、收货、缺料分析和导入工作流页面与响应式交互。

## V1.0.0 新增能力（开发树）

- 独立外部物料 Provider 适配层：统一 `search()/detail()/normalize()`、候选数据模型、字段/单位保守标准化、错误分类、超时、有限重试、限流和短期缓存。
- DigiKey 官方 Product Search API v4 适配器（OAuth2 client credentials）；凭据只从服务端环境变量或受保护密钥文件读取，不写入数据库、日志或镜像。
- 外部候选查询、详情、参数映射、与本地物料并排字段/参数对比、逐字段人工确认、空值不覆盖、关键字段确认、重复物料提示、revision 并发冲突与外部来源追溯（`external_data_records`、审计）；不保存价格/币种/成本，不自动创建或覆盖参数模板。
- 外部 API 未配置/禁用/认证失败/超时/DNS/429/5xx/响应异常/空结果时的降级：错误信息脱敏，本地建档、编辑、库存、BOM、采购、导入导出保持可用。
- API Token（`pst_` 前缀、256 位随机、SHA-256 摘要、仅创建时显示一次）、Scope（`materials:*`、`inventory:*`、`projects:*`、`purchase:*`、`attachments:*`、`data:*`）、创建/撤销/过期、用户禁用/降权即时生效；Token 权限始终是所属用户 RBAC ∩ Scope，不能访问系统管理、用户、审计和令牌管理接口；Bearer 认证与 CSRF 规则分离。
- 前端新增：新建物料页外部候选查询/字段与参数映射；物料详情外部更新对比确认与来源记录；系统管理“外部 API”配置/连接测试；独立“API 令牌”页与系统管理令牌页；响应式适配。
- 安全加固：全局 CSP/安全响应头、请求体大小限制、XLSX 归档条目/解压大小/路径检查、导入列数限制、SQLite/PostgreSQL 查询索引优化、OpenAPI 认证/错误/CSRF 说明完善。
- 运维与质量：`b1e4f7a9c2d3` 迁移（API Token、外部来源、查询索引）、v0.2.0 非空库双库升级测试、性能基准脚本与真实结果、SQLite 备份恢复演练脚本与结果、依赖审计、Docker Compose 配置校验、CI 增强（依赖/镜像扫描、容器健康检查、Compose 校验）。

### 尚未纳入当前开发树或未完成验证

- 库存预留、通知、国际化、主题、第三方深度集成（P3，待确认）。
- 采购价格、金额、币种、成本；条码、二维码、扫码、标签打印；ERP/MRP/生产工单；原生移动 App。
- 独立采购收货冲销/更正流程（通用库存冲销明确拒绝采购收货关联流水）。
- 真实供应商 API 凭据联网验收、Docker 镜像构建/容器启动、真实 Authelia 回归、独立安全审计与镜像扫描未在本开发环境完成；详见 [验收报告](docs/acceptance-v1.0.0.md)。

## 技术架构

| 层 | 技术 |
|---|---|
| 前端 | Vue 3、TypeScript、Vite、Vue Router、Pinia、Naive UI |
| 后端 | Python 3.12、FastAPI、Pydantic 2、SQLAlchemy 2.x、Alembic、Uvicorn、psycopg 3 |
| 数据库 | SQLite 默认 / PostgreSQL 可选 |
| 认证 | 原生 OIDC（Authorization Code + PKCE）、本地管理员、RBAC |
| 部署 | 单容器同源 UI/API、SQLite/PostgreSQL Compose、本地附件 |
| 测试和文档 | Pytest、Vitest、Playwright、Ruff、MkDocs Material |
| CI/CD | GitHub Actions / Gitea Actions |

## 快速开始（本地开发）

需要 Python 3.12、Node.js 24（npm）。详细说明见 [开发指南](docs/development.md)。

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install --upgrade pip
backend/.venv/bin/pip install -e "backend[test,dev]" -c backend/requirements.lock
npm ci --prefix frontend

mkdir -p data secrets
openssl rand -base64 48 > secrets/app_secret

export PARTSTOW_SECRET_KEY_FILE="$PWD/secrets/app_secret"
export PARTSTOW_DATA_DIR="$PWD/data"
export PARTSTOW_DATABASE_URL="sqlite:///$PWD/data/db/partstow.sqlite"
export PARTSTOW_BASE_URL="http://localhost:5173"
cd backend
.venv/bin/alembic upgrade head
.venv/bin/partstow admin create admin
.venv/bin/uvicorn app.main:create_app --factory --reload --port 8000
```

另开终端启动前端（Vite 已将 `/api` 代理到 8000）：

```bash
cd frontend
npm run dev
```

打开 `http://localhost:5173`。首次启动没有默认账号，必须先用 `partstow admin create` 创建本地管理员。

### 测试

```bash
cd backend
.venv/bin/pytest -q
.venv/bin/pytest -q --db=postgres
npm run build --prefix ../frontend
npm test --prefix ../frontend

# 可选：性能基准、备份恢复演练与依赖审计（详见开发/验收文档）
.venv/bin/python scripts/qa_perf.py --output ../docs/qa/performance-v1.0.0.json
.venv/bin/python scripts/qa_backup_restore.py --output ../docs/qa/backup-restore-v1.0.0.json
```

PostgreSQL 测试会自动启动测试依赖 `pgserver` 中的嵌入式 PostgreSQL 16.2。Docker 镜像本次未在当前环境构建（Docker socket 无权限）；构建命令与限制见 [deployment.md](docs/deployment.md)。

## Docker 部署（配置已提供，待容器环境验证）

```bash
cp .env.example .env
# 编辑 .env：设置 PARTSTOW_BASE_URL、TZ，并将 PARTSTOW_SECRET_KEY 设为
# `openssl rand -base64 48` 的输出；PostgreSQL 模式再设置 POSTGRES_PASSWORD
chmod 600 .env
docker compose build
docker compose up -d
docker compose exec partstow partstow admin create admin
```

默认使用命名卷 `partstow-data` 持久化 `/data`。如需改为宿主机绑定目录 `./data:/data`，请确保该目录对容器内 UID 10001 可写（例如 `sudo chown -R 10001:10001 ./data`）；具体说明见 [部署方案](docs/deployment.md)。

PostgreSQL 模式：

```bash
docker compose -f compose.postgres.yaml build
docker compose -f compose.postgres.yaml up -d
```

当前没有已发布镜像；`compose.yaml` 中的 `image` 是本地 1.2.0 标签；v1.2.0 已提交并推送 `main` 并创建/推送 tag `v1.2.0`，但镜像/Release 未发布。仓库已配置 GitHub Release→GHCR 发布 workflow（需先在 GitHub Release 页面创建 `v*` Release），以及 Gitea→GitHub 镜像和 GitHub Pages 文档 workflow；设置方法与尚未执行的验证项见 [开发指南](docs/development.md) 和 [部署方案](docs/deployment.md)。完整配置、反代、升级、备份恢复与未验证项见 [部署方案](docs/deployment.md)、[配置参考](docs/configuration.md) 和 [备份恢复](docs/backup.md)。

## 文档索引

- [文档总览](docs/index.md)
- [V1.2.0 实现状态](docs/implementation-status-v1.2.0.md)（当前版本）
- [V1.2.0 验收报告](docs/acceptance-v1.2.0.md)
- [V1.2.0 Release Notes](RELEASE_NOTES_v1.2.0.md)
- [V1.1.0 实现状态](docs/implementation-status-v1.1.0.md)
- [V1.1.0 验收报告](docs/acceptance-v1.1.0.md)
- [V1.1.0 Release Notes](RELEASE_NOTES_v1.1.0.md)
- [V1.0.0 实现状态与验证记录（历史）](docs/implementation-status.md)
- [V1.0.0 验收报告（历史）](docs/acceptance-v1.0.0.md)
- [V0.2.0 实现状态（历史归档）](docs/implementation-status-v0.2.0.md)
- [V0.1.0 实现状态（历史归档）](docs/implementation-status-v0.1.0.md)
- [产品需求（PRD）](docs/PRD.md)
- [功能清单](docs/FEATURES.md)
- [版本路线图](docs/ROADMAP.md)
- [系统架构](docs/ARCHITECTURE.md) 与 [ADR-0001](docs/decisions/ADR-0001.md)、[ADR-0002](docs/decisions/ADR-0002-v0.1.0-implementation.md)、[ADR-0003](docs/decisions/ADR-0003-v0.2.0-workflow.md)、[ADR-0004](docs/decisions/ADR-0004-external-material-providers.md)、[ADR-0005](docs/decisions/ADR-0005-api-tokens-and-scopes.md)、[ADR-0006](docs/decisions/ADR-0006-ai-intelligence.md)、[ADR-0007](docs/decisions/ADR-0007-mcp-and-webhooks.md)、[ADR-0008](docs/decisions/ADR-0008-bom-engineering.md)
- [外部物料 API 配置](docs/configuration.md) 与 [API Token 与 Scope](docs/api.md)
- [REST API](docs/api.md)
- [认证与安全](docs/security.md)
- [开发指南](docs/development.md)
- [用户指南](docs/user-guide.md)
- [备份、恢复与数据迁移](docs/backup.md)

开发者参见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [AGENTS.md](AGENTS.md)。

## License

开源许可证待项目所有者确定；目前没有正式 LICENSE 文件。选择许可证后再发布可分发构件。
