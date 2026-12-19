# PartStow — 配置参考

> 状态：V1.2.0 BOM Engineering 开发树已实现；外部 Provider、AI/MCP/Webhook 配置沿用 v1.0.0/v1.1.0，v1.2.0 **未新增配置项或环境变量**。所有 `PARTSTOW_*` 变量由 `backend/app/core/config.py` 在启动时校验；配置无效时应用拒绝启动，不会静默回退。`.env` 示例见仓库根目录 `.env.example`，不得提交真实密钥。

## 1. 基本配置

| 变量 | 默认值 / 示例 | 说明 |
|---|---|---|
| `PARTSTOW_DATABASE_URL` | `sqlite:////data/db/partstow.db` | SQLite 或 PostgreSQL 连接串。`postgresql://` 会自动改用 `psycopg` 驱动；也可直接写 `postgresql+psycopg://` |
| `PARTSTOW_DATA_DIR` | `/data` | 数据根目录；SQLite 文件父目录、附件和导入临时文件都在此目录下创建 |
| `PARTSTOW_BASE_URL` | `https://parts.example.com` | 外部公开地址，用于 OIDC 回调、登录后跳转和 Secure Cookie 判定；必须为无路径的 http(s) 地址 |
| `PARTSTOW_SECRET_KEY` | 无 | 会话 Cookie 与 OIDC state Cookie 的 HMAC 签名密钥，至少 32 字节 |
| `PARTSTOW_SECRET_KEY_FILE` | 无 | 从受保护文件读取密钥；与 `PARTSTOW_SECRET_KEY` 互斥 |
| `PARTSTOW_LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` / `CRITICAL` |
| `TZ` | `Asia/Shanghai` | 容器及默认展示时区；数据库时间始终为 UTC |
| `PARTSTOW_TIMEZONE` | 见 `TZ` | 可选的显式时区覆盖；如未设置则使用 `TZ`，默认 `Asia/Shanghai` |
| `PARTSTOW_TRUSTED_PROXIES` | 空 | 逗号分隔的可信反向代理 IP/主机；仅配置后启用可信 `X-Forwarded-*` 处理 |
| `PARTSTOW_FRONTEND_DIST` | 无 | 可选的前端构建产物目录；Docker 镜像设置为 `/app/frontend/dist`，本地开发通常不设置 |
| `PARTSTOW_SESSION_TTL_HOURS` | `12` | 服务端会话有效期（1–720 小时） |
| `PARTSTOW_UPLOAD_MAX_SIZE` | `26214400`（25 MiB） | 单个上传文件或导入文件的最大字节数 |
| `PARTSTOW_UPLOAD_ALLOWED_EXTENSIONS` | 见下 | 允许上传的附件扩展名，逗号或空白分隔 |
| `PARTSTOW_IMPORT_MAX_ROWS` | `2000` | 单次 CSV/XLSX 导入的最大数据行数 |

`PARTSTOW_UPLOAD_ALLOWED_EXTENSIONS` 默认值：

```text
.pdf,.png,.jpg,.jpeg,.gif,.webp,.bmp,.txt,.csv,.md,.xlsx,.xls,.doc,.docx,.ppt,.pptx,
.zip,.7z,.gz,.step,.stp,.igs,.iges,.stl,.dxf,.gbr,.ger,.drl,.kicad_pcb,.kicad_sch,
.sch,.brd,.sp,.cir,.lib,.mod
```

附件按实际字节内容识别 PNG/JPEG/GIF/WebP/BMP/PDF 后可内联预览；其他文件和外链只能以下载方式访问。不要依赖扩展名做安全判断，服务端同时限制大小、随机化存储路径，并在下载/预览响应中添加 `X-Content-Type-Options: nosniff`；预览还带受限 CSP 和私有缓存策略。

本仓库的 Compose 配置默认使用 `.env` 中的 `PARTSTOW_SECRET_KEY` 环境变量：Docker Compose（非 Swarm）会把 `secrets` 以 `root:root 0400` 挂载，而应用容器以非 root 用户运行（参见 [Docker Compose secret 权限讨论](https://stackoverflow.com/questions/78766147/how-to-use-docker-compose-secrets-with-a-non-root-user-when-a-file-is-required)）。`PARTSTOW_SECRET_KEY_FILE` 适用于直接运行、systemd 或能够控制文件所有权的编排；不要把同一个密钥同时配置为两种形式。`.env.example` 中的空值会让 Compose 拒绝启动，避免误用弱默认值。

### 互斥与校验规则

- 必须配置 `PARTSTOW_SECRET_KEY` 或 `PARTSTOW_SECRET_KEY_FILE` 之一；同时配置会被拒绝。
- `PARTSTOW_OIDC_ENABLED=true` 时必须配置 issuer、client id 与 client secret。
- `PARTSTOW_OIDC_CLIENT_SECRET` 与 `PARTSTOW_OIDC_CLIENT_SECRET_FILE` 互斥。
- 数据库地址仅接受 SQLite 或 PostgreSQL。
- 如果 `PARTSTOW_BASE_URL` 使用 `https://`，会话 Cookie 自动带 `Secure`；HTTP 本地开发不带。
- 配置校验错误中不会打印密钥内容。
- `PARTSTOW_DIGIKEY_CLIENT_ID` 与 `PARTSTOW_DIGIKEY_CLIENT_SECRET`（或 `_FILE`）必须同时配置或同时留空；只配置其中一个会拒绝启动。

## 2. OIDC / Authelia

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PARTSTOW_OIDC_ENABLED` | `false` | 是否启用原生 OIDC 登录入口 |
| `PARTSTOW_OIDC_ISSUER_URL` | 无 | IdP issuer URL，必须与发现文档及 ID Token `iss` 一致（末尾斜杠会被规范化） |
| `PARTSTOW_OIDC_CLIENT_ID` | 无 | 注册的客户端 ID |
| `PARTSTOW_OIDC_CLIENT_SECRET` | 无 | 客户端密钥；生产环境推荐使用文件形式 |
| `PARTSTOW_OIDC_CLIENT_SECRET_FILE` | 无 | 从受保护文件读取客户端密钥 |
| `PARTSTOW_OIDC_SCOPES` | `openid profile email` | 请求 scope |
| `PARTSTOW_OIDC_GROUP_CLAIM` | `groups` | 用于角色映射的 claim 名称 |
| `PARTSTOW_OIDC_TOKEN_AUTH_METHOD` | `client_secret_basic` | token 端点客户端认证方式：`client_secret_basic` 或 `client_secret_post` |

实现采用 Authorization Code + PKCE（S256），使用发现文档、JWKS 验签并校验 issuer、audience、签名、有效期、state 与 nonce。回调地址固定为：

```text
{PARTSTOW_BASE_URL}/api/v1/auth/oidc/callback
```

group→本地角色的映射不在环境变量中，而由管理员在系统设置页面（`PATCH /api/v1/settings` 的 `oidc_group_role_mappings`）配置。未在映射中的用户会被拒绝，**不会**按邮箱、用户名或显示名自动合并到本地账号。管理员应至少保留一个可独立登录的本地 Admin 账号作为 IdP 故障恢复路径。

PartStow 只从 ID Token 读取映射 claim（不调用 userinfo）。对接 Authelia 4.39.x 时，客户端至少允许 `openid profile email groups` scope，并在 Authelia 的 `claims_policies` 中把 `groups`（以及用户名/显示名所需的 `preferred_username`、`name`）加入 ID Token；`PARTSTOW_OIDC_SCOPES` 需包含 `groups`。本次验证使用 Authelia v4.39.28 的独立 TLS 实例，完成登录、退出、group→role 映射、未映射/禁用用户拒绝和 IdP 不可达时本地管理员登录；实际部署的 scope、claim 策略和反向代理配置仍需按目标环境复核。

Authelia 客户端的关键配置骨架（实际密钥使用受保护的文件或哈希，不要提交）：

```yaml
identity_providers:
  oidc:
    claims_policies:
      partstow:
        id_token: [groups, preferred_username, name, email]
    clients:
      - client_id: partstow
        client_name: PartStow
        client_secret: '<hashed-or-protected-secret>'
        redirect_uris:
          - 'https://<partstow-host>/api/v1/auth/oidc/callback'
        scopes: [openid, profile, email, groups]
        response_types: [code]
        grant_types: [authorization_code]
        token_endpoint_auth_method: client_secret_basic
        claims_policy: partstow
```

`client_secret` 应与 PartStow 的 `PARTSTOW_OIDC_CLIENT_SECRET` 对应；PartStow 使用 `client_secret_basic` 时，Authelia 客户端也要允许该认证方式。

## 3. 本地管理员

没有默认账号或默认密码。首次运行后使用 CLI 创建本地管理员：

```bash
PARTSTOW_SECRET_KEY_FILE=/path/to/secret \
PARTSTOW_DATA_DIR=/data \
PARTSTOW_DATABASE_URL=sqlite:////data/db/partstow.db \
partstow admin create admin
```

密码通过交互式提示或 `--password-stdin` 输入，最少 12 个字符，且不得等于用户名。`partstow admin reset-password` 是受控恢复命令，仅允许重置具有 Admin 角色的账号。数据库必须先完成迁移（Docker 入口会自动执行；本地手动执行 `alembic upgrade head`）。

## 4. 运行时系统设置

以下设置由管理员保存在数据库 `app_settings` 表中，优先于环境默认值：

- `timezone`：展示时区，同时由 `/api/v1/meta` 提供给前端。
- `oidc_group_role_mappings`：OIDC group 名称到 `Admin` / `Editor` / `Operator` / `Viewer` 的显式映射。
- `ai_provider_config`：AI 全局启用状态、任务模型覆盖和数据处理策略（非凭据）；由“系统管理 → AI 配置”维护。
- `mcp_server_config`：MCP 服务运行时启停；默认继承 `PARTSTOW_MCP_ENABLED`，管理员可在“系统管理 → MCP 服务”覆盖。

## 5. PostgreSQL 与备份工具

PostgreSQL 模式通过 `PARTSTOW_DATABASE_URL` 切换，核心功能与 SQLite 使用同一套 SQLAlchemy 模型、迁移和业务测试。切换 DSN 只改变连接目标，不会自动迁移已有业务数据。

`partstow backup create` 和 `partstow backup restore` 在 PostgreSQL 模式下依赖与目标服务器兼容的 `pg_dump` / `pg_restore` 客户端。官方 Docker 镜像已安装 `postgresql-client`；本地环境需自行安装。SQLite 备份使用 SQLite Online Backup API，不依赖外部工具。

## 6. 示例

本地开发（从仓库根目录）：

```bash
export PARTSTOW_SECRET_KEY_FILE="$PWD/secrets/app_secret"
export PARTSTOW_DATA_DIR="$PWD/data"
export PARTSTOW_DATABASE_URL="sqlite:///$PWD/data/db/partstow.sqlite"
export PARTSTOW_BASE_URL="http://localhost:5173"
export PARTSTOW_TRUSTED_PROXIES="127.0.0.1"
```

Docker Compose 配置示例见 [deployment.md](deployment.md)。

## 7. 外部物料 API Provider

外部物料 API 是可选增强；不配置时应用仍可运行，所有本地业务不受影响。凭据只在服务端读取，不写入数据库、API 响应、日志或前端构建产物。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PARTSTOW_DIGIKEY_CLIENT_ID` | 无 | DigiKey 官方 API 的 OAuth2 Client ID |
| `PARTSTOW_DIGIKEY_CLIENT_SECRET` | 无 | DigiKey Client Secret；与 `_FILE` 互斥 |
| `PARTSTOW_DIGIKEY_CLIENT_SECRET_FILE` | 无 | 从受保护文件读取 DigiKey Client Secret |
| `PARTSTOW_EXTERNAL_API_CONNECT_TIMEOUT_SECONDS` | `5` | 连接超时（>0 且 ≤60） |
| `PARTSTOW_EXTERNAL_API_REQUEST_TIMEOUT_SECONDS` | `15` | 单次请求超时（>0 且 ≤120；管理员可在 Provider 配置中按 Provider 覆盖 1–60 秒） |
| `PARTSTOW_EXTERNAL_API_MAX_RETRIES` | `2` | 可重试错误（超时/网络/429/5xx）的最大重试次数（0–5） |
| `PARTSTOW_EXTERNAL_API_RETRY_BACKOFF_SECONDS` | `0.5` | 指数退避基础秒数（0–10） |
| `PARTSTOW_EXTERNAL_API_MAX_RETRY_WAIT_SECONDS` | `5` | 单次重试最大等待；超过则不等待重试并返回限流/错误（0–30） |
| `PARTSTOW_EXTERNAL_API_RATE_LIMIT_PER_MINUTE` | `60` | 每 Provider 本机每分钟请求上限（1–600；可在页面覆盖） |
| `PARTSTOW_EXTERNAL_API_CACHE_TTL_SECONDS` | `600` | 搜索响应短期缓存 TTL（0–86400；0 表示禁用响应缓存；候选快照最少保留 1800 秒） |
| `PARTSTOW_EXTERNAL_API_MAX_PAGE_SIZE` | `50` | 搜索分页上限（1–100） |

`PARTSTOW_DIGIKEY_CLIENT_ID`/`SECRET` 配置后，Provider 默认启用（未配置时默认禁用）。管理员可在“系统管理 → 外部 API”设置启用状态、请求超时、每分钟限流和缓存 TTL，并执行连接测试；无法在页面输入或查看密钥。Provider 非敏感配置和最近成功/错误状态保存在 `app_settings`，API 只返回凭据来源（环境变量/密钥文件）和必需变量名。Provider 的启用/禁用和修改配置写审计日志。

外部候选查询、对比、应用和来源追溯接口见 [api.md](api.md)，故障降级与数据使用约束见 [security.md](security.md) 和 [ADR-0004](decisions/ADR-0004-external-material-providers.md)。真实供应商凭据联网验收尚未完成。

配置凭据后，维护者/运维可使用实时验证脚本按默认样例（或 `--mpn`、`--sku`、`--keyword` 覆盖）执行真实 API 验收并生成报告：

```bash
cd backend
.venv/bin/python scripts/qa_provider_live.py \
  --output ../docs/qa/provider-live-v1.0.0.json
```

未配置凭据时脚本以退出码 2 输出 `not_configured`，API-02 保持未验证；只有真实 MPN/SKU/关键词查询、详情和字段检查全部成功且返回 `passed: true` 时，才能按报告记录 API-02 实网验收结果。脚本不会输出凭据或原始 Provider 响应体。

### API Token 相关配置

API Token 的创建、Scope、过期和撤销通过 `/api/v1/api-tokens` 与页面管理，不需要新增环境变量。Token 仅保存摘要；会话 Cookie 签名密钥仍由 `PARTSTOW_SECRET_KEY`/`_FILE` 管理。Token 管理与 Scope 设计见 [ADR-0005](decisions/ADR-0005-api-tokens-and-scopes.md) 与 [api.md](api.md)。

参见 [security.md](security.md)、[deployment.md](deployment.md) 与 [backup.md](backup.md)。

## 8. AI Provider（v1.1.0，可选）

AI 默认关闭；未配置/关闭时所有 AI 功能返回明确错误，本地核心业务不受影响。API Base、API Key 和模型只从服务端环境或受保护文件读取，不写入数据库/日志/前端。管理员可在“系统管理 → AI 配置”查看脱敏状态、连接测试、启用状态、任务模型路由和数据处理策略；用户发送前会看到数据处理策略并确认。运行时的 `ai_provider_config` 覆盖默认启用状态/任务模型/策略，不覆盖凭据。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PARTSTOW_AI_ENABLED` | `false` | AI 默认启用状态；管理员可通过运行时设置覆盖（凭据仍需服务端配置） |
| `PARTSTOW_AI_API_BASE` | 无 | OpenAI-compatible Chat Completions API 根地址（绝对 http/https URL，通常以 `/v1` 结尾；如完整以 `/chat/completions` 结尾也支持） |
| `PARTSTOW_AI_API_KEY` | 无 | API Key；与 `_FILE` 互斥；本地 Ollama 等无需认证的服务可留空 |
| `PARTSTOW_AI_API_KEY_FILE` | 无 | 从受保护文件读取 API Key |
| `PARTSTOW_AI_MODEL` | 无 | 默认模型名；未配置则 AI 视为未配置 |
| `PARTSTOW_AI_MODEL_PART_CANDIDATE` | 无 | 智能建档任务模型（否则默认模型） |
| `PARTSTOW_AI_MODEL_EXTRACTION` | 无 | Datasheet 解析任务模型 |
| `PARTSTOW_AI_MODEL_SEARCH` | 无 | 自然语言搜索任务模型 |
| `PARTSTOW_AI_MODEL_COMPARISON` | 无 | 比较摘要任务模型 |
| `PARTSTOW_AI_CONNECT_TIMEOUT_SECONDS` | `5` | 连接超时（>0 且 ≤60） |
| `PARTSTOW_AI_REQUEST_TIMEOUT_SECONDS` | `60` | 单次模型请求超时（>0 且 ≤300） |
| `PARTSTOW_AI_MAX_RETRIES` | `1` | 可重试错误（超时/网络/429/5xx）最大重试次数（0–3） |
| `PARTSTOW_AI_RETRY_BACKOFF_SECONDS` | `0.5` | 指数退避基础秒数（0–10） |
| `PARTSTOW_AI_MAX_RETRIES_WAIT_SECONDS` | `10` | 单次重试最大等待（0–60） |
| `PARTSTOW_AI_MAX_CONCURRENCY` | `2` | 单进程并发模型请求上限（1–8） |
| `PARTSTOW_AI_MAX_INPUT_CHARS` | `60000` | 输入字符上限（1000–300000） |
| `PARTSTOW_AI_MAX_OUTPUT_TOKENS` | `2000` | 单次输出 Token 上限（100–16000） |
| `PARTSTOW_AI_MAX_PDF_PAGES` | `50` | Datasheet 读取页数上限（1–500） |
| `PARTSTOW_AI_MAX_PDF_BYTES` | `20971520` | Datasheet 文件大小上限（默认 20 MiB） |
| `PARTSTOW_AI_JOB_RETENTION_DAYS` | `90` | AI 任务/候选保留期（1–3650）；已应用证据/来源记录保留策略见安全文档 |
| `PARTSTOW_AI_DATA_POLICY` | 内置说明 | 展示给用户的数据处理策略默认文本；管理员可在运行时覆盖（最长 2000 字符） |

AI 凭据/Base/Model 的组合校验：API Base 必须合法；若 API Key 与 `_FILE` 同时提供会拒绝启动。AI 使用服务端 admin 配置的外部 URL，不做 Webhook 那样的目标白名单；部署者应确保服务端只能访问获准的 Provider 网络。

## 9. MCP（v1.1.0，可选）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PARTSTOW_MCP_ENABLED` | `false` | 默认是否启用 MCP；管理员可在系统管理覆盖（`mcp_server_config`） |
| `PARTSTOW_MCP_RATE_LIMIT_PER_MINUTE` | `120` | 每 Token/分钟请求上限（1–6000） |
| `PARTSTOW_MCP_MAX_CONCURRENCY` | `4` | 并发请求上限（1–64） |
| `PARTSTOW_MCP_MAX_REQUEST_BODY_BYTES` | `1048576` | 请求体上限（1 KiB–16 MiB） |

MCP 端点 `/mcp`（同时接受 `/mcp/`）；认证使用现有 API Token `Authorization: Bearer`，不使用环境变量凭据。所需 Scope 见 [api.md](api.md) 与系统管理状态接口。当前不是完整 OAuth，详见 [security.md](security.md) 与 ADR-0007。

## 10. Webhook（v1.1.0，可选）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PARTSTOW_WEBHOOK_ENABLED` | `true` | 启用 Webhook 事件发射/Worker；设为 false 时不会创建/投递事件；订阅管理仍可见但需重启使环境值生效 |
| `PARTSTOW_WEBHOOK_POLL_INTERVAL_SECONDS` | `2` | Worker 轮询间隔（0.2–60 秒） |
| `PARTSTOW_WEBHOOK_ALLOWED_HOSTS` | 空 | 逗号/空白分隔的明确允许内网主机名（解析为私有/回环等地址时绕过私网拒绝；不是开放全部私网） |
| `PARTSTOW_WEBHOOK_ALLOWED_PORTS` | `80,443,8080,8443` | 允许的目标端口集合（1–65535） |
| `PARTSTOW_WEBHOOK_RETENTION_DAYS` | `30` | 已完成/失败事件与投递历史保留期（1–3650）；Worker 定期清理 |

每个订阅还可配置 URL、事件、分类/制造商/物料/项目过滤、签名密钥、1–60 秒超时、1–20 次最大尝试次数、0–3600 秒初始退避和启用状态。签名密钥加密密钥由 `PARTSTOW_SECRET_KEY`/`_FILE` 派生；**更换应用密钥后需重新设置/轮换全部既有订阅密钥**。SSRF 校验在创建、更新、测试和每次投递时执行；内网 ntfy 等目标必须同时满足允许主机与端口配置。运行时不提供 Webhook 全局开关的管理 API，需通过环境变量重启生效。

参见 [security.md](security.md)、[api.md](api.md)、[deployment.md](deployment.md) 与 [ADR-0007](decisions/ADR-0007-mcp-and-webhooks.md)。
