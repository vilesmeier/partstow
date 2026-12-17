# PartStow — 开发指南

> 状态：V0.1.0 开发基线已实现。本文命令已在本地环境中验证（除特别标注外）；Docker 构建因当前开发环境无法访问 Docker 守护进程而未实际执行；OIDC 已用真实 Authelia 4.39.28 独立 TLS 实例验证，Docker/反向代理组合仍待验证。

## 1. 技术栈及版本

- 后端：Python 3.12、FastAPI、Pydantic 2、SQLAlchemy 2.x、Alembic、Uvicorn、psycopg 3。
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
│   │   │   ├── attachment/      # 本地文件与外链
│   │   │   ├── import_export/   # CSV/XLSX 导入任务与导出
│   │   │   └── report/          # 全局搜索与仪表盘读模型
│   │   └── main.py              # create_app 工厂，同源 SPA 静态服务
│   ├── migrations/              # Alembic 迁移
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
└── .github/workflows/ci.yml、.gitea/workflows/ci.yml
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

# 仅迁移测试
.venv/bin/pytest tests/test_migrations.py -q
.venv/bin/pytest tests/test_migrations.py -q --db=postgres

# 前端构建与测试
npm run build --prefix frontend
npm test --prefix frontend

# 浏览器 E2E（先启动后端和前端开发服务器，并准备一个本地账号）
cd frontend
npx playwright install --with-deps chromium
E2E_USERNAME=admin E2E_PASSWORD='your-local-password' \
  PLAYWRIGHT_BASE_URL=http://127.0.0.1:5173 npx playwright test

# 容器构建（需要可用的 Docker 守护进程；本开发环境未验证）
docker build -t partstow:0.1.0-dev .
```

测试中使用的数据库是临时 SQLite 文件或嵌入式 PostgreSQL，不会连接生产库。未执行的检查必须在任务或 PR 中明确写出，不得将“未执行”写成“通过”。

## 5. 数据库与迁移规则

- 表结构由 SQLAlchemy 模型定义，Alembic 迁移是唯一的结构变更入口。
- 当前迁移版本：`372e7769954c`（初始 schema `5ed94d6ba401` + 幂等键表）。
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
| httpx / PyJWT / cryptography | OIDC 发现、token 交换与 ID Token 验签 | 仅 OIDC 启用时访问外部 IdP；外部内容不进入日志 |
| python-multipart / openpyxl | 上传表单、XLSX 导入导出 | 上传大小与扩展名受配置限制 |
| tzdata | IANA 时区 | 容器环境中的时区数据 |
| pgserver（仅测试） | 嵌入式 PostgreSQL 16.2 | 仅用于测试，不随生产镜像安装；测试矩阵可自动启动 |
| pytest / ruff | 测试与静态检查 | 锁定在本地/CI 环境 |
| Vue / Vue Router / Pinia / Naive UI | SPA、路由、状态、组件 | 前端组件与状态管理 |
| Vite / Vue / TypeScript 工具链 | 构建与类型检查 | Node 24；生产由后端同源提供静态资源 |
| Vitest / Playwright | 前端单元与 E2E | `frontend/e2e/smoke.spec.ts` 覆盖未登录跳转、OIDC 错误提示和本地登录到仪表盘；浏览器与系统库需按环境安装 |
| MkDocs Material（仅文档） | 文档站点 | 通过 `backend[docs]` 安装；不进入生产镜像 |

所有 Python 直接、测试与文档依赖在 `backend/pyproject.toml` 中固定精确版本，运行时传递依赖在 `backend/requirements.lock` 锁定；前端依赖在 `package-lock.json` 锁定。依赖漏洞扫描（如 `pip-audit`/`npm audit`）尚未作为本版本验证门禁执行，发布前应加入并记录结果。开源许可证仍待项目所有者确定。

## 7. CI/CD

`.github/workflows/ci.yml` 与 `.gitea/workflows/ci.yml` 执行：

1. 后端 Ruff 检查与格式校验；
2. SQLite 测试；
3. PostgreSQL 测试（通过 `pgserver` 自动运行）；
4. 前端构建与 Vitest；
5. GitHub 流水线额外构建单容器镜像并通过 Playwright 运行 E2E 冒烟（自建 SQLite 数据库与本地 E2E 账号，不使用真实密钥）；Gitea 流水线当前执行后端与前端构建/单元测试。

CI 中不包含真实 IdP、生产数据库或密钥。正式发布、tag 与镜像推送仍需维护者批准并完成发布门禁。

## 8. 已知限制（当前开发树）

- 许可证未定。
- Docker 镜像构建在本开发环境未执行；Compose 配置需要按真实环境验证。
- OIDC 已用测试 IdP 自动化验证协议/错误路径，并用真实 Authelia 4.39.28 验证登录、退出、映射、拒绝和本地管理员回退；尚未与 Docker/OpenResty/1Panel 生产拓扑组合联调。
- 物料导入在创建模式支持通过 `param:<key>` 映射动态参数值，更新模式不修改动态参数；分类/基础单位/quantity_scale 的导入修改不支持，仍需人工编辑。
- 附件安全预览属于 V0.2.0，本版本只提供授权下载。
- 仓库内 Playwright 自动化基线是 4 个冒烟用例；补充浏览器流程验证已执行但脚本尚未全部固化为仓库用例。
- 性能目标（N-01～N-09）尚未进行正式压测与记录。

参见 [api.md](api.md)、[configuration.md](configuration.md)、[backup.md](backup.md) 与 [ROADMAP.md](ROADMAP.md)。
