# PartStow

**From Parts to Projects.**

A lightweight, self-hosted parts inventory, BOM, and procurement management system for electronics engineers and research teams.

PartStow 是面向电子硬件研发、电力电子、嵌入式系统及小型科研团队的轻量级、自托管物料管理系统。目标是把技术参数、物料库存、项目 BOM、缺料分析、采购和收货入库联系起来，而不引入完整 ERP 的复杂性。

> **当前状态：V0.2.0 Workflow（P1）已在开发树实现，待完整验收。** 项目、版本化 BOM、缺料、采购需求/订单/分批收货、项目领用、替代料、附件安全预览、业务导出和对应 Vue 页面已落地。未创建 v0.2.0 tag、未推送、未发布镜像；Docker 镜像构建尚未在当前环境实机验证，OIDC 已用真实 Authelia 4.39.28 独立 TLS 实例验证登录/退出/映射，Docker 与反向代理组合部署待验证。本文不把开发成果表述为正式发布。范围与验收以 [PRD](docs/PRD.md)、[FEATURES](docs/FEATURES.md)、[ROADMAP](docs/ROADMAP.md) 与 [实现状态](docs/implementation-status.md) 为准。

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

## V0.2.0 新增能力（开发树）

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
- 新增项目/BOM、采购需求/订单、收货、缺料分析和导入工作流页面与响应式交互；Docker/Compose 标签更新为 `partstow:0.2.0-dev`。

### 尚未纳入当前开发树

- 外部物料 API、API Token（V1.0.0）。
- 库存预留、通知、国际化、主题、第三方深度集成（P3，待确认）。
- 采购价格、金额、币种、成本；条码、二维码、扫码、标签打印；ERP/MRP/生产工单；原生移动 App。
- 独立采购收货冲销/更正流程（通用库存冲销明确拒绝采购收货关联流水）。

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

当前没有已发布镜像；`compose.yaml` 中的 `image` 是本地开发标签。仓库已配置 GitHub Release→GHCR 发布 workflow（需先在 GitHub Release 页面创建 `v*` Release），以及 Gitea→GitHub 镜像和 GitHub Pages 文档 workflow；设置方法与尚未执行的验证项见 [开发指南](docs/development.md) 和 [部署方案](docs/deployment.md)。完整配置、反代、升级、备份恢复与未验证项见 [部署方案](docs/deployment.md)、[配置参考](docs/configuration.md) 和 [备份恢复](docs/backup.md)。

## 文档索引

- [文档总览](docs/index.md)
- [V0.2.0 实现状态与验证记录](docs/implementation-status.md)（当前开发树）
- [V0.1.0 实现状态（历史归档）](docs/implementation-status-v0.1.0.md)
- [产品需求（PRD）](docs/PRD.md)
- [功能清单](docs/FEATURES.md)
- [版本路线图](docs/ROADMAP.md)
- [系统架构](docs/ARCHITECTURE.md) 与 [ADR-0001](docs/decisions/ADR-0001.md)、[ADR-0002](docs/decisions/ADR-0002-v0.1.0-implementation.md)、[ADR-0003](docs/decisions/ADR-0003-v0.2.0-workflow.md)
- [REST API](docs/api.md)
- [认证与安全](docs/security.md)
- [开发指南](docs/development.md)
- [用户指南](docs/user-guide.md)
- [备份、恢复与数据迁移](docs/backup.md)

开发者参见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [AGENTS.md](AGENTS.md)。

## License

开源许可证待项目所有者确定；目前没有正式 LICENSE 文件。选择许可证后再发布可分发构件。
