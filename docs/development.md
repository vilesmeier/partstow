# PartStow — 开发指南

> 状态：V1.2.0 BOM Engineering 开发树已实现（版本号 1.2.0，基于 tag `v1.1.0`），已提交并推送 `main` 并创建/推送 tag `v1.2.0`；未发布 Docker 镜像/Release。本文命令已在本地环境中验证（除特别标注外）；Docker 构建因当前开发环境无法访问 Docker 守护进程而未实际执行；真实 Authelia 4.39.28 与目标 MCP 客户端兼容性未在本版本重跑；真实 DigiKey/AI Provider 凭据未提供，Provider/AI 仅完成适配器与契约测试。验证记录见 [V1.2.0 验收报告](acceptance-v1.2.0.md)；v1.1.0 历史见 [V1.1.0 验收报告](acceptance-v1.1.0.md)。

## 1. 技术栈及版本

- 后端：Python 3.12、FastAPI、Pydantic 2、SQLAlchemy 2.x、Alembic、Uvicorn、psycopg 3。
- 可选集成：官方 MCP Python SDK（`mcp==1.30.0`）、pypdf（`7.4.1`，本地 PDF 文本层提取）、OpenAI-compatible AI Provider HTTP 适配器、httpx Webhook 投递；AI/MCP/Webhook 均不是核心业务强制依赖。
- 前端：Vue 3、TypeScript、Vite、Vue Router、Pinia、Naive UI。
- 测试：Pytest、Vitest、Playwright（E2E 需浏览器环境）。
- 代码质量：Ruff、TypeScript/Vue 类型检查、ESLint/Prettier（按前端工程配置）。
- 部署与文档：Docker Compose、GitHub Actions / Gitea Actions、MkDocs Material。
- 版本在 `backend/pyproject.toml`、`backend/requirements.lock` 与 `frontend/package-lock.json` 中锁定；`requirements.lock` 由干净虚拟环境生成，包含运行时传递依赖。

## 2. 目录结构

```text
partstow/
├── backend/
│   ├── app/
│   │   ├── api/                 # 统一错误处理、路由汇总、FastAPI 依赖
│   │   ├── core/                # 配置、数据库、错误、日志、单位与精度、安全
│   │   ├── modules/
│   │   │   ├── auth/            # 本地登录、会话、OIDC、RBAC、用户
│   │   │   ├── audit/           # 审计日志
│   │   │   ├── system/          # 设置、健康状态、备份恢复、CLI 支撑
│   │   │   ├── category/        # 分类树、参数模板与继承、单位校验
│   │   │   ├── material/        # 物料、制造商、供应商、渠道、标签、批量编辑
│   │   │   ├── inventory/       # 库位、批次、结存、流水与库存事务
│   │   │   ├── project/         # 项目、版本化 BOM、缺料与快照
│   │   │   ├── purchase/        # 采购需求、订单、分配与分批收货
│   │   │   ├── attachment/      # 本地文件与外链
│   │   │   ├── import_export/   # CSV/XLSX 导入任务与导出
│   │   │   ├── external/        # Provider 适配、DigiKey、候选对比/应用、来源
│   │   │   └── report/          # 全局搜索与仪表盘读模型
│   │   └── main.py              # create_app 工厂，同源 SPA 静态服务
│   ├── migrations/              # Alembic 迁移
│   ├── scripts/                 # QA 性能基准与备份恢复演练脚本
│   ├── tests/                   # 单元、API、并发、权限、迁移、备份测试
│   ├── pyproject.toml
│   └── requirements.lock
├── frontend/                    # Vue 3 + TypeScript
├── docker/entrypoint.sh
├── docs/
├── Dockerfile
├── compose.yaml                 # SQLite 单容器
├── compose.postgres.yaml        # 可选 PostgreSQL
├── .env.example
├── mkdocs.yml
├── .github/workflows/       # ci.yml、docker-publish.yml、mkdocs-pages.yml
└── .gitea/workflows/        # mirror_push.yml
```

## 3. 本地开发准备

需要 Python 3.12、Node.js 24（含 npm）。推荐从仓库根目录操作。

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install --upgrade pip
backend/.venv/bin/pip install -e "backend[test,dev,docs]" -c backend/requirements.lock
npm ci --prefix frontend
mkdir -p data secrets
openssl rand -base64 48 > secrets/app_secret
```

当前开发/测试环境使用 `pgserver` 作为测试依赖，可自动启动 PostgreSQL 16.2，无需本机数据库服务。生产部署不依赖 `pgserver`。

### 运行后端（SQLite）

```bash
export PARTSTOW_SECRET_KEY_FILE="$PWD/secrets/app_secret"
export PARTSTOW_DATA_DIR="$PWD/data"
export PARTSTOW_DATABASE_URL="sqlite:///$PWD/data/db/partstow.sqlite"
export PARTSTOW_BASE_URL="http://localhost:5173"
cd backend
.venv/bin/alembic upgrade head
.venv/bin/partstow admin create admin
.venv/bin/uvicorn app.main:create_app --factory --reload --port 8000
```

### 运行前端

```bash
cd frontend
npm run dev
```

Vite 开发服务器将 `/api` 代理到 `http://127.0.0.1:8000`。前端开发端口默认 5173；如更改 `PARTSTOW_BASE_URL`，OIDC 回调地址也要相应调整。

### 构建文档

```bash
cd /path/to/partstow
backend/.venv/bin/mkdocs serve
# 或严格构建
backend/.venv/bin/mkdocs build --strict
```

### 真实 Authelia 验证

2026-12-18 使用 Authelia v4.39.28 独立二进制完成本地端到端验证（测试配置、测试用户、证书和客户端密钥均位于临时目录，不含仓库）。关键条件是：

- Authelia 以 HTTPS 提供服务，PartStow 的 `PARTSTOW_BASE_URL` 为 HTTPS，并在浏览器上下文中禁用自签名证书校验；测试用 CA 通过 `SSL_CERT_FILE` 供后端 httpx 校验。
- Authelia 客户端使用 `client_secret_basic`、redirect URI `/api/v1/auth/oidc/callback`、scope `openid profile email groups`，`claims_policies` 将 `groups`/`preferred_username`/`name` 写入 ID Token，并启用 PKCE。
- `PARTSTOW_OIDC_SCOPES` 包含 `groups`，`PARTSTOW_OIDC_GROUP_CLAIM=groups`；group→role 映射通过管理 API/系统设置配置为 `engineers → Editor`。

验证结果：真实浏览器登录成功并显示 `alice`/`Editor`；退出后回到 PartStow 登录页且会话失效；清除 group 映射后用户被拒绝并显示未映射提示；禁用该用户后登录被拒绝并显示禁用提示；停止 Authelia 后本地管理员仍可登录。自动化协议矩阵仍由测试 IdP 用例覆盖。

### PostgreSQL 本地运行

```bash
export PARTSTOW_DATABASE_URL="postgresql+psycopg://partstow:password@localhost:5432/partstow"
cd backend
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:create_app --factory --reload --port 8000
```

## 4. 验证命令

```bash
# 后端静态检查
cd backend
.venv/bin/ruff check app tests
.venv/bin/ruff format --check app tests

# SQLite 全套测试（含迁移升级/回退、并发、权限、OIDC 测试 IdP、备份恢复）
.venv/bin/pytest -q

# PostgreSQL 全套测试（自动使用嵌入式 PostgreSQL）
.venv/bin/pytest -q --db=postgres

# 迁移测试：空库升降级、V0.1.0→head、V0.2.0→V1.0.0、V1.0.0→V1.1.0、V1.1.0 非空数据→V1.2.0
.venv/bin/pytest tests/test_migrations.py tests/test_workflow_migrations.py tests/test_v1_migrations.py -q
.venv/bin/pytest tests/test_migrations.py tests/test_workflow_migrations.py tests/test_v1_migrations.py -q --db=postgres

# V1 功能/安全测试（Token、外部 Provider 契约、降级、映射/应用/来源、安全头）
.venv/bin/pytest tests/test_api_tokens.py tests/test_external_api.py tests/test_external_normalize.py tests/test_v1_security.py -q

# V1.1 功能测试（AI/Webhook/MCP/比较，包含官方 MCP Python SDK 客户端真实 HTTP 流程）
.venv/bin/pytest tests/test_ai.py tests/test_webhooks.py tests/test_mcp.py tests/test_mcp_client_integration.py -q

# V1.2 BOM Engineering 测试（工程属性/复制/树/校验/批量/导入模板与策略/多根计划/导出/AI/MCP）
.venv/bin/pytest tests/test_bom_engineering.py -q

# 真实 MCP 客户端端到端（测试内启动真实 uvicorn + 使用官方 SDK ClientSession）
.venv/bin/pytest tests/test_mcp_client_integration.py -q

# 前端构建与测试
npm run build --prefix frontend
npm test --prefix frontend

# 浏览器 E2E（先启动后端和前端开发服务器，并准备一个本地账号）
cd frontend
npx playwright install --with-deps chromium
E2E_USERNAME=admin E2E_PASSWORD='your-local-password' \
  PLAYWRIGHT_BASE_URL=http://127.0.0.1:5173 npx playwright test

# 性能基准（合成 20,000 物料 / 100,000 流水；真实结果写入 docs/qa/）
.venv/bin/python scripts/qa_perf.py --output ../docs/qa/performance-v1.0.0.json

# 备份恢复演练（真实 CLI 归档 + 隔离目录恢复 + 业务校验）
.venv/bin/python scripts/qa_backup_restore.py --output ../docs/qa/backup-restore-v1.0.0.json

# 真实供应商 API 验收（需要合法凭据；未配置时退出码 2/not_configured）
.venv/bin/python scripts/qa_provider_live.py --output ../docs/qa/provider-live-v1.0.0.json

# 依赖审计
python -m pip install pip-audit==2.10.1
pip-audit -r requirements.lock
(cd ../frontend && npm audit --omit=dev --audit-level=high)

# 容器构建（需要可用的 Docker 守护进程；本开发环境未验证）
docker build -t partstow:1.2.0 .
```

测试中使用的数据库是临时 SQLite 文件或嵌入式 PostgreSQL，不会连接生产库。未执行的检查必须在任务或 PR 中明确写出，不得将“未执行”写成“通过”。

`e2e/workflow.spec.ts` 需要 Admin 或 Editor 账号（`material.edit`、`inventory.write`、`bom.write`、`purchase.write`）。测试通过真实 API 建立唯一测试数据，再通过浏览器完成主流程；同一 spec 同时包含桌面与 360px 移动端用例。`e2e/smoke.spec.ts` 保留未登录/OIDC 错误/本地登录基线。`e2e/stable.spec.ts` 覆盖 API Token 创建/一次性显示/撤销、外部 Provider 未配置时的回退与手工建档、系统外部 API 设置页、360px 移动端页面，不需要真实供应商凭据。`e2e/v1_1.spec.ts` 覆盖 v1.1 的系统 AI/MCP/Webhook 标签、AI 未配置回退、AI 智能建档与 Datasheet 面板、真实数据器件比较和 360px 新页面；该 spec 已通过 Playwright 测试发现/语法检查，但当前开发环境未能安装 Playwright Chromium（浏览器下载不可用），因此尚未实际运行。

## 5. 数据库与迁移规则

- 表结构由 SQLAlchemy 模型定义，Alembic 迁移是唯一的结构变更入口。
- 当前迁移版本：`9e4c2a7b1f63`（V0.1.0 schema `372e7769954c` + V0.2.0 `f93d81d608cb` + V1.0.0 `b1e4f7a9c2d3` + V1.1.0 AI/Webhook 表/索引 + V1.2.0 BOM 工程列/约束/索引与 `import_templates` 表）；`down_revision=d5f8a2c9e1b7`，V1.2.0 迁移只新增列/索引/约束，不修改既有列语义。
- 修改模型后必须生成迁移并在 SQLite、PostgreSQL 上执行升级测试；如涉及降级，附降级说明。
- 初始迁移内置角色（Admin、Editor、Operator、Viewer）与物料内部编号序列 `part`。
- 数量使用 `BIGINT` 标度整数；API 使用十进制字符串，禁止二进制浮点。
- 库存结存、流水、幂等记录、业务来源和审计在同一事务提交；并发通过条件更新和有限重试处理。

## 6. 依赖说明与维护

| 依赖 | 用途 | 说明 |
|---|---|---|
| FastAPI / Uvicorn / Pydantic | REST API、验证、ASGI 运行 | 版本锁定；生产不启用调试 |
| SQLAlchemy / Alembic | ORM、事务、双库迁移 | 同步 Unit of Work；SQLite 使用 WAL/外键/忙等待 |
| psycopg 3 | PostgreSQL 驱动 | 生产 PostgreSQL 必需；`psycopg[binary]` 提供二进制 wheel |
| Argon2-cffi | 本地密码哈希 | 使用 Argon2id 默认参数，密码策略由服务层校验 |
| httpx / PyJWT / cryptography | OIDC 发现、token 交换与 ID Token 验签；外部 Provider HTTP 客户端 | 仅访问配置的 IdP/Provider；密钥不进入日志；HTTPS 请求在数据库事务外执行 |
| mcp（官方 Python SDK） | MCP Server（Streamable HTTP/FastMCP）、工具/资源/提示注册 | 仅 MCP 端点使用；只读工具、自定义 Bearer API Token；锁定 `mcp==1.30.0`；上游维护；不引入独立 MCP 服务；不声称为完整 OAuth |
| pypdf | 本地 PDF 文本层提取 | 纯 Python、无系统 PDF 依赖；限制页数/字节/字符；不执行嵌入脚本；锁定 `pypdf==7.4.1`；无 OCR/视觉 |
| python-multipart / openpyxl | 上传表单、XLSX 导入导出 | 上传大小与扩展名受配置限制；XLSX 额外做 ZIP 条目/解压/路径检查 |
| tzdata | IANA 时区 | 容器环境中的时区数据 |
| pgserver（仅测试） | 嵌入式 PostgreSQL 16.2 | 仅用于测试，不随生产镜像安装；测试矩阵可自动启动 |
| pytest / ruff | 测试与静态检查 | 锁定在本地/CI 环境 |
| Vue / Vue Router / Pinia / Naive UI | SPA、路由、状态、组件 | 前端组件与状态管理 |
| Vite / Vue / TypeScript 工具链 | 构建与类型检查 | Node 24；生产由后端同源提供静态资源 |
| Vitest / Playwright | 前端单元与 E2E | 冒烟、Workflow、Stable 与 v1.1 E2E；浏览器与系统库需按环境安装；dev 依赖漏洞状态见 security.md |
| MkDocs Material（仅文档） | 文档站点 | 通过 `backend[docs]` 安装；不进入生产镜像 |

所有 Python 直接、测试与文档依赖在 `backend/pyproject.toml` 中固定精确版本，运行时传递依赖在 `backend/requirements.lock` 锁定；前端依赖在 `package-lock.json` 锁定。V1.0.0 已执行 `pip-audit -r backend/requirements.lock`（无已知漏洞）与 `npm audit --omit=dev`（无已知漏洞），并把两者加入 CI `security` job；V1.1.0 新增 `mcp==1.30.0` 与 `pypdf==7.4.1` 后已使用 `pip-audit -r requirements.lock` 复验（在当前锁定版本下无已知漏洞，缓存目录需指向可写路径）。前端 devDependencies 的已知审计问题与 CI 镜像扫描（Trivy）状态见 [security.md](security.md)。开源许可证仍待项目所有者确定。

## 7. CI/CD

`.github/workflows/ci.yml` 只在 GitHub 上执行：

1. 后端 Ruff 检查与格式校验；
2. SQLite 测试；
3. PostgreSQL 测试（通过 `pgserver` 自动运行）；
4. 文档严格构建（`mkdocs build --strict`）；
5. 依赖安全扫描（`pip-audit` 与前端生产依赖 `npm audit`）；
6. 前端构建与 Vitest；
7. 单容器镜像构建、Compose 配置校验、容器启动/迁移/健康检查与 Trivy 镜像扫描；
8. 通过 Playwright 运行 E2E（自建 SQLite 数据库与本地 E2E 账号，不使用真实密钥）。

测试 CI 中不包含真实 IdP、生产数据库或密钥；发布 workflow 使用仓库 Secrets（如 `MIRROR_TOKEN`）和平台自动令牌，不在仓库中保存真实凭据。正式镜像/Release 发布与镜像推送仍需维护者批准并完成发布门禁。

`.github/workflows/` 中的 job 均以 `github.server_url == 'https://github.com'` 为条件，只在 GitHub 上执行；即使 Gitea Actions 扫描该目录，这些 job 也会跳过。Gitea 侧不运行测试 CI，只保留 `.gitea/workflows/mirror_push.yml` 镜像同步 workflow。

### GitHub 镜像、GHCR 与 GitHub Pages 发布

仓库另有三个发布型 workflow；它们都带有服务器地址判断，不会在错误平台执行：

- `.gitea/workflows/mirror_push.yml`：由 Gitea Actions 执行，把分支、标签和 Git LFS 对象镜像到 GitHub。需要仓库变量 `MIRROR_REPO`（`owner/repo`）和 Gitea 用户级（或组织级）Actions Secret `MIRROR_TOKEN`（GitHub PAT，对目标仓库具有 Contents 读写权限；由于镜像包含 `.github/workflows`，还需 Workflows 读写权限，经典 PAT 对应 `repo` + `workflow` scope；不要在仓库级用同名密钥覆盖共享 Secret）；源端读取使用 Gitea 自动提供的 `GITEA_TOKEN`。运行器需要安装 `git-lfs`，目标仓库分支保护须允许该 token 强推。GitHub 推送固定经运行器本机 `http://127.0.0.1:7890` HTTP 代理访问 `github.com`（并清除 `no_proxy` 中可能存在的 GitHub 直连例外）；Gitea 源端拉取不套用该代理设置。该任务会强推并清理 GitHub 上仅存在的分支/标签，不创建 GitHub Release。
- `.github/workflows/docker-publish.yml`：仅在 GitHub 上由 `release: published` 触发；要求 Release tag 以 `v` 开头，使用 `GITHUB_TOKEN` 登录 GHCR。把 `ghcr.io/<owner>/<repo>` 推送为 Release tag，稳定版额外推送 `latest`（预发布不加）。第一次发布需要维护者在 GitHub 上手动创建 Release；Gitea 侧的镜像 workflow 不创建 Release。
- `.github/workflows/mkdocs-pages.yml`：仅在 GitHub 上执行。PR 只运行 `mkdocs build --strict` 校验；push 到 `main`（且 docs、`mkdocs.yml`、文档依赖或本工作流变更）或 `main` 上的手动运行会部署到 GitHub Pages。首次使用需在 GitHub 仓库 Settings → Pages → Source 选择 “GitHub Actions”。workflow 会把 `MKDOCS_SITE_URL` 注入构建，默认推导为 `https://<owner>.github.io/<repo>/`；自定义域名或用户站点可设置仓库变量 `PAGES_SITE_URL` 覆盖。`mkdocs.yml` 通过 `!ENV` 读取该地址并生成 sitemap。

当前 `mkdocs.yml` 将 `docs/superpowers/plans/` 中的 V0.1.0/V0.2.0/V1.0.0 实施计划纳入导航；GitHub Pages 会发布这些计划页面。如果这些内容应保持内部使用，需要另行调整导航、`docs/index.md` 和 Pages workflow 的校验规则。

这些发布 workflow 尚未在真实 Gitea→GitHub 推送、GitHub Release/GHCR 或 GitHub Pages 上执行验证；本地只验证了 Python 版本、文档严格构建和 workflow 脚本语法。正式使用前应先在 GitHub 仓库完成 Pages、Release 和 Actions 权限设置，再记录首次运行结果。

## 8. 已知限制（当前开发树）

- 许可证未定。
- Docker 镜像构建在本开发环境未执行（Docker 守护进程不可用）；Compose 文件已通过 `docker compose config -q`，容器启动/健康检查与 Trivy 扫描配置在 CI 中但未在本机实机验证。
- OIDC 协议/错误路径由测试 IdP 自动化覆盖；真实 Authelia 4.39.28 验证属于 V0.1.0 历史记录，本版本未重跑，也未与 Docker/OpenResty/1Panel 生产拓扑组合联调。
- 真实 DigiKey 凭据未提供，API-02 只完成适配器/契约测试，未实网验收；Provider 缓存/限流为单进程内存实现。
- 真实 AI Provider 凭据/模型服务未提供，AI-01/02/04/07 的真实模型质量、供应商数据使用条款和提示注入对抗未实网验收；当前 AI 相关测试使用受控 HTTP 契约传输（MockTransport），PDF 解析使用合成 PDF。OCR/视觉未实现。
- 真实 Authelia 与目标 MCP 客户端兼容性未验证；仅官方 MCP Python SDK 客户端通过真实 HTTP 端到端测试；MCP 是自定义 Bearer 而非完整 OAuth，OAuth-only 客户端需网关或后续支持。真实 Webhook 接收端（如 ntfy）未联调。
- Docker 构建/空库启动/已有数据升级、镜像扫描与独立安全审计在当前环境未完成；AI/MCP/Webhook 真实生产出站网络与反向代理组合需在目标环境验证。
- 物料导入在创建模式支持通过 `param:<key>` 映射动态参数值，更新模式不修改动态参数；分类/基础单位/quantity_scale 的导入修改不支持，仍需人工编辑。
- 采购收货流水不能通过通用库存冲销接口更正；独立采购收货冲销/更正流程尚未实现。
- 合并采购需求在预览确认后直接生成 `ordered` 订单；手工独立订单使用可编辑草稿。订单已下单后的数量变化必须走审计调整接口。
- Docker 镜像与 Compose/反向代理组合仍未在本开发环境验证；Docker 构建命令只作为交付配置说明。
- 仓库内 Playwright 自动化基线包含冒烟、Workflow 和 Stable 流程；外部候选并排对比的真实供应商浏览器全流程待凭据验证。
- 性能基准与备份恢复演练已执行并记录（合成数据、隔离环境）；真实生产数据量、硬件和网络条件下的结果需按实际环境复核，RPO/RTO 仍为设计目标。

参见 [api.md](api.md)、[configuration.md](configuration.md)、[backup.md](backup.md) 与 [ROADMAP.md](ROADMAP.md)。
