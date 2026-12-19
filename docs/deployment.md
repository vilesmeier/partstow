# PartStow — 部署与运行

> 状态：V1.2.0 BOM Engineering 开发树已实现（基于 tag `v1.1.0`），Dockerfile、SQLite Compose 与 PostgreSQL Compose 配置已更新为 `partstow:1.2.0` 本地标签；**已提交并推送 `main` 并创建/推送 tag `v1.2.0`；未发布镜像/Release；镜像构建与容器启动尚未实际验证**。当前开发环境无法访问 Docker 守护进程（socket 权限拒绝）；`compose.yaml` 与 `compose.postgres.yaml` 已通过 `docker compose config -q`（使用临时环境变量），镜像构建/容器启动/数据卷升级需在目标环境复核。真实 Authelia 4.39.28、目标 MCP 客户端、真实供应商/AI Provider 凭据未在本版本实测。以下命令是交付配置的使用说明，首次部署必须在目标主机上实测并把结果记录到发布记录中。

## 1. 交付形态

- 默认单应用容器：多阶段构建，Node/Vite 生成前端静态资源，Python/FastAPI 同源提供 API 与 UI。
- SQLite + 本地附件 + 持久化 `/data`；不强制 Redis、MinIO、消息队列或独立 Web 容器。
- 可选 PostgreSQL：同一应用镜像，只改 `PARTSTOW_DATABASE_URL`。Compose 示例包含 PostgreSQL 服务。
- 镜像内应用以非 root 用户 `partstow`（UID 10001）运行。
- 应用启动前由 `docker/entrypoint.sh` 执行 `alembic upgrade head`；数据库迁移失败时容器不启动。
- 健康检查路径：`/api/v1/health/live`、`/api/v1/health/ready`。
- 容器端口：8080。
- 外部物料 Provider 是可选功能；启用 DigiKey 需要在 `.env`/部署 Secret 中提供 `PARTSTOW_DIGIKEY_CLIENT_ID` 与服务端凭据（或 `_FILE`），并允许容器访问 `https://api.digikey.com`。未配置时应用启动与本地功能完全不受影响；不要在 Compose 文件或镜像中硬编码凭据。
- AI 是可选功能：默认关闭；需要在服务端 `.env`/Secret 提供 OpenAI-compatible `PARTSTOW_AI_API_BASE`、`PARTSTOW_AI_MODEL` 和（需要时）`PARTSTOW_AI_API_KEY`/`_FILE`，再由管理员启用。需要允许容器出站访问配置的 AI Provider；未配置/关闭时本地核心不受影响。`/mcp` 默认关闭，使用现有 API Token 自定义 Bearer；Webhook 为可选出站，需要目标接收端网络可达；新配置项详见 [configuration.md](configuration.md)。
- 容器以非 root 用户运行，Compose 增加 `no-new-privileges` 和 `cap_drop: ALL`；健康检查与入口迁移保持默认。API Token 和外部来源记录存于数据库，会随备份一起保留/恢复；不需要额外环境变量。

## 2. SQLite Compose 部署

从仓库根目录：

```bash
cp .env.example .env
# 编辑 .env：设置 PARTSTOW_BASE_URL、TZ，并将 PARTSTOW_SECRET_KEY 设为
# `openssl rand -base64 48` 的输出；PostgreSQL 模式再设置 POSTGRES_PASSWORD
chmod 600 .env
```

`compose.yaml` 默认把会话密钥作为环境变量从 `.env` 注入容器，并使用命名卷 `partstow-data` 持久化 `/data`（SQLite 数据库、附件和导入文件）。`PARTSTOW_SECRET_KEY` 必须由部署者生成且不能提交到 Git。当前配置不采用 Docker Compose `secrets` 是因为 Compose（非 Swarm）以 root 只读方式挂载 secret，与本镜像的非 root 运行用户不兼容；`PARTSTOW_SECRET_KEY_FILE` 仍然完全支持直接运行、systemd 或其他能够正确设置文件所有权的编排。

如果需要宿主机直接访问数据目录，把 `compose.yaml` 中的 `partstow-data:/data` 改成 `./data:/data`，并确保容器内 UID 10001 可写：

```bash
mkdir -p data
sudo chown -R 10001:10001 data
```

否则 SQLite 或附件写入会因权限不足失败。命名卷适合默认单容器部署；访问其内容可通过 `docker compose cp` 或临时挂载卷完成。

```bash
docker compose build
docker compose up -d
docker compose ps
```

创建第一个本地管理员（没有默认账号）：

```bash
docker compose exec partstow partstow admin create admin
```

管理员密码通过交互式输入；成功后访问 `PARTSTOW_BASE_URL` 并登录。此步骤需要数据库已经完成迁移，入口脚本已自动执行。

如需启用外部物料查询，在 `.env` 中配置 `PARTSTOW_DIGIKEY_CLIENT_ID` 与 `PARTSTOW_DIGIKEY_CLIENT_SECRET`（推荐使用宿主机文件挂载并让容器 UID 10001 可读，或在编排中注入 Secret），重启容器后由管理员在“系统管理 → 外部 API”执行连接测试并确认启用。凭据不会写入数据库或日志；限制容器出站访问可作为额外的网络加固。

升级前先备份数据库与附件并停止写入；应用更新后由入口自动迁移。若新版本 migration 失败，按 [backup.md](backup.md) 回滚应用与数据。

## 3. PostgreSQL Compose 部署

```bash
docker compose -f compose.postgres.yaml build
docker compose -f compose.postgres.yaml up -d
docker compose -f compose.postgres.yaml exec partstow partstow admin create admin
```

`compose.postgres.yaml` 启动 `postgres:16-alpine`，数据库名为 `partstow`、用户为 `partstow`，密码通过 `.env` 的 `POSTGRES_PASSWORD` 提供。应用 DSN 为：

```text
postgresql+psycopg://partstow:<password>@db:5432/partstow
```

密码中的 `@`、`:`、`/` 等字符需要 URL 编码，否则 DSN 无法解析；建议使用随机 base64url 密码或通过外部配置管理。Compose 中的 `.env` 同时用于应用 `env_file` 和密码插值，确保权限受控。数据库数据使用命名卷 `partstow-postgres`，附件仍保存在宿主机的 `./data`。

如果使用已有 PostgreSQL 实例，可只使用 `compose.yaml` 的 `partstow` 服务，修改 `PARTSTOW_DATABASE_URL` 并删除 SQLite 数据卷依赖。切换 DSN **不会**自动迁移已有业务数据；需要按 [backup.md](backup.md) 的显式导出/导入流程处理。

## 4. 反向代理与 HTTPS

- 推荐在宿主机使用 OpenResty/Nginx/1Panel 终止 TLS，将上游指向 `127.0.0.1:8080`（本 Compose 默认只监听宿主回环）。
- OpenResty 与应用都运行在 Docker 时，使用共享网络的 `partstow:8080` 作为上游，而不是容器内的 localhost，并可按需移除宿主端口。
- `PARTSTOW_BASE_URL` 必须与公开域名一致，OIDC 回调地址为 `${PARTSTOW_BASE_URL}/api/v1/auth/oidc/callback`。
- 应用只信任显式配置的转发来源：设置 `PARTSTOW_TRUSTED_PROXIES`（逗号分隔的代理 IP/CIDR/主机名），否则不启用转发头处理。
- HTTPS 终止在代理时，`PARTSTOW_BASE_URL` 使用 `https://`，会话 Cookie 自动启用 `Secure`。
- 不将数据库端口、附件目录或内部管理路径直接暴露到公网。反向代理应限制请求体大小到与 `PARTSTOW_UPLOAD_MAX_SIZE` 匹配。
- 生产关闭调试与不必要的开发端口；本实现没有启用 FastAPI debug。
- 代理需传递正确的主机与协议头（`Host`、`X-Forwarded-For`、`X-Forwarded-Proto`），并且只允许受信任代理连接应用；`PARTSTOW_TRUSTED_PROXIES` 必须与实际代理地址/网段一致。不要信任任意来源的转发头。
- 反向代理应允许上传与导入所需的时间（建议 `client_max_body_size` 略大于上传上限，`proxy_read_timeout` 至少 120 秒，CSV/XLSX 导入和备份操作可能较慢），并禁止在访问日志中记录 `Authorization`、Cookie 查询参数或请求体。
- 建议设置 `X-Forwarded-Proto $scheme`、`X-Forwarded-For $proxy_add_x_forwarded_for`、`X-Forwarded-Host $host`，由代理统一强制 HTTPS 跳转；应用的 Cookie `Secure` 判定依赖 `PARTSTOW_BASE_URL=https://...`。启用 HSTS 时先确认所有子域支持 HTTPS。
- 不要依赖反向代理认证代替 PartStow 自身认证与 RBAC；即使代理已认证，应用仍要求有效会话/Token 并校验权限与 CSRF。

Nginx/OpenResty 示例（按实际域名、证书和代理地址调整）：

```nginx
server {
    listen 443 ssl http2;
    server_name parts.example.com;
    ssl_certificate     /etc/ssl/parts/fullchain.pem;
    ssl_certificate_key /etc/ssl/parts/privkey.pem;

    client_max_body_size 30m;   # 略大于 PARTSTOW_UPLOAD_MAX_SIZE
    proxy_read_timeout 180s;
    proxy_send_timeout 180s;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header Authorization $http_authorization;  # 仅转发，不写访问日志
        proxy_http_version 1.1;
        proxy_set_header Connection "";
    }
}
```

对应 PartStow 部署应设置 `PARTSTOW_BASE_URL=https://parts.example.com` 与 `PARTSTOW_TRUSTED_PROXIES=127.0.0.1`（或实际代理网段）。Authelia 的 OIDC 客户端 redirect URI 必须是 `https://parts.example.com/api/v1/auth/oidc/callback`，客户端需提供应用所需的 `openid profile email groups` scope（按 Authelia claims policy 配置）；应用侧凭据通过 `PARTSTOW_OIDC_*` 环境变量/文件提供，不在代理或前端保存。

## 5. 数据目录与配置

容器持久化路径：

```text
/data/db/partstow.db        # SQLite 默认（实际取决于 PARTSTOW_DATABASE_URL）
/data/attachments/          # 本地附件
/data/imports/temporary/    # 导入原文件临时/任务文件
```

本地开发、直接运行 uvicorn 与配置项见 [configuration.md](configuration.md)。所有 `PARTSTOW_*` 变量在启动时校验，敏感值不写入日志。`PARTSTOW_DATA_DIR`、数据库连接、附件路径都应指向持久化存储并做好主机级备份。

## 6. 运维与可观测性

- live 只表示进程存活；ready 检查数据库连接与数据目录可写。外部 OIDC、反向代理或外部 API 故障不会使本地核心功能不就绪。
- 应用输出 JSON 结构化日志，带 request id、方法、路径、状态与耗时；不记录请求体、Cookie、密码、令牌或 client secret。
- 业务事件在审计日志中记录操作者、时间、对象、结果和 request id。管理员可在系统设置页查看。
- 外部 Provider 的配置更新、连接测试、候选应用有独立审计动作；Provider 日志只含 Provider、错误类型、上游状态/request id 与请求 ID，不含凭据或原始响应。Provider 不可用不应导致健康检查失败。
- 当前不提供 Prometheus 指标接口；可使用 HTTP 健康探针或反向代理日志接入外部监控。
- 数据库/附件备份通过 `partstow backup`；注意这是应用数据备份，应用密钥、OIDC client secret 和外部备份存储凭据必须单独备份。
- 附件上传和导入的临时目录会随任务积累，当前版本没有自动清理任务；应定期检查并配合主机备份/清理策略。删除导入任务原文件前先确认任务结果无需复核。

## 7. 升级与回滚

1. 先读取新版本 CHANGELOG 与 migration 摘要。V0.1.0 到 V0.2.0 的 schema head 从 `372e7769954c` 升级到 `f93d81d608cb`；V0.2.0 到 V1.0.0 从 `f93d81d608cb` 升级到 `b1e4f7a9c2d3`；V1.0.0 到 V1.1.0 从 `b1e4f7a9c2d3` 升级到 `d5f8a2c9e1b7`；V1.1.0 到 V1.2.0 从 `d5f8a2c9e1b7` 升级到 `9e4c2a7b1f63`，为 `boms` 增加类型/设计版本/链接/维护人/状态等工程属性，为 `bom_versions` 增加说明/前序版本/设计版本/文档/修订号，为 `bom_items` 增加 DNP/启用/来源/供应商/稳定身份与 `child_bom_version_id`/`child_snapshot_json`，并新增 `import_templates` 表。迁移保留用户、角色、OIDC 身份关联、物料、参数、库位、批次、结存、流水、项目/BOM 历史版本、采购需求/订单/收货、附件、API Token、外部来源记录、AI/Webhook 数据与系统设置；不会要求删除已有数据库或改写既有列语义。
2. 停止写入（最佳方式是停止应用容器），按 [backup.md](backup.md) 生成并校验备份，并把备份文件复制出容器或卷。
3. 记录当前镜像/版本、数据库类型和 schema revision。
4. 拉取/构建固定版本镜像并启动；入口自动迁移。不要在多个应用进程同时运行 migration。若已在 GitHub 创建 `v*` Release，可由 `.github/workflows/docker-publish.yml` 构建并推送 `ghcr.io/<owner>/<repo>:<tag>`；该流水线尚未在真实 Release 上验证，未发布时仍可本地构建。
5. 验证 health、登录、物料/库存查询和一个受控的写入流程。
6. 如启用了 AI/MCP/Webhook，验证管理员配置页、AI 连接测试（需要真实凭据）、MCP 使用 API Token 的只读调用、Webhook 测试投递与投递历史；并在关闭新增模块时回归核心业务。
7. 若启动或数据校验失败，停止写入并按备份恢复到上一版本；跨版本备份恢复须确认版本兼容性，当前恢复 CLI 要求备份 `app_version` 与当前软件一致。V0.1.0/V0.2.0/V1.0.0/V1.1.0 的备份应由对应版本软件恢复后再升级，不能用 V1.2.0 软件直接恢复旧版本备份。

## 8. 当前环境未验证项

- `docker build` 与 Compose 启动：开发环境无 Docker socket 权限，未执行；`docker compose config -q` 已对两个 Compose 文件通过。Docker 构建、容器启动、入口迁移和健康检查已在 CI 配置，但未在本机实测。
- 真实镜像的安全扫描（Trivy）：CI 已配置，本开发环境未执行。
- Gitea→GitHub 镜像、GitHub Release→GHCR 与 GitHub Pages 发布 workflow：文件已配置，尚未在真实 GitHub 上运行；首次运行结果需补记。
- 真实 Authelia 4.39.28 的登录、退出、映射与拒绝路径已在 V0.1.0 历史阶段验证；本版本未重跑，OpenResty/1Panel 与 Docker 的组合拓扑尚未联调。
- PostgreSQL 模式下 `pg_dump`/`pg_restore`：自动化测试使用 pgserver 提供的 16.2 客户端已验证备份恢复；生产目标服务器版本兼容性仍需核对，镜像安装的 `postgresql-client` 版本以构建基础镜像为准。
- 真实供应商 API（DigiKey）凭据验收未执行；外部 Provider 的缓存/限流为单进程内存实现，多 worker 部署需评估供应商条款与共享限流方案。
- 真实 AI Provider 凭据/模型服务、目标 MCP 客户端兼容性、真实 Authelia/Webhook 接收端、生产出站网络策略未验证；MCP 使用自定义 Bearer，不是完整 OAuth；AI OCR/视觉未实现。
- V1.2.0 新迁移的 Docker 空库启动与 v1.1.0 数据卷升级尚未在 Docker 实机执行（当前环境 Docker socket 无权限）；SQLite/PostgreSQL 进程测试已覆盖非空 v1.1.0 数据升级/回退。Docker 守护进程可用后须在目标主机补验镜像构建、空库启动、v1.1.0 数据卷升级和健康检查。

配置见 [configuration.md](configuration.md)，备份见 [backup.md](backup.md)，安全见 [security.md](security.md)。
