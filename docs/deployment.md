# PartStow — 部署与运行

> 状态：V0.2.0 Workflow 已在开发树实现，Dockerfile、SQLite Compose 与 PostgreSQL Compose 配置已更新为 `partstow:0.2.0-dev` 本地开发标签。当前开发环境无法访问 Docker 守护进程，**镜像构建与容器启动尚未实际验证**；正式镜像也尚未发布。真实 Authelia 4.39.28 已在独立 TLS 实例验证登录/退出/映射，OpenResty/1Panel 与 Docker 的组合拓扑未联调。以下命令是交付配置的使用说明，首次部署必须在目标主机上实测并把结果记录到发布记录中。

## 1. 交付形态

- 默认单应用容器：多阶段构建，Node/Vite 生成前端静态资源，Python/FastAPI 同源提供 API 与 UI。
- SQLite + 本地附件 + 持久化 `/data`；不强制 Redis、MinIO、消息队列或独立 Web 容器。
- 可选 PostgreSQL：同一应用镜像，只改 `PARTSTOW_DATABASE_URL`。Compose 示例包含 PostgreSQL 服务。
- 镜像内应用以非 root 用户 `partstow`（UID 10001）运行。
- 应用启动前由 `docker/entrypoint.sh` 执行 `alembic upgrade head`；数据库迁移失败时容器不启动。
- 健康检查路径：`/api/v1/health/live`、`/api/v1/health/ready`。
- 容器端口：8080。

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
- 当前不提供 Prometheus 指标接口；可使用 HTTP 健康探针或反向代理日志接入外部监控。
- 数据库/附件备份通过 `partstow backup`；注意这是应用数据备份，应用密钥、OIDC client secret 和外部备份存储凭据必须单独备份。
- 附件上传和导入的临时目录会随任务积累，当前版本没有自动清理任务；应定期检查并配合主机备份/清理策略。删除导入任务原文件前先确认任务结果无需复核。

## 7. 升级与回滚

1. 先读取新版本 CHANGELOG 与 migration 摘要。V0.1.0 到 V0.2.0 的 schema head 从 `372e7769954c` 升级到 `f93d81d608cb`，新增项目、BOM、采购、收货、分配表，扩展 `alternative_parts` 与 `stock_movements`，并允许 BOM 导入任务类型；迁移保留 V0.1.0 数据。
2. 停止写入（最佳方式是停止应用容器），按 [backup.md](backup.md) 生成并校验备份，并把备份文件复制出容器或卷。
3. 记录当前镜像/版本、数据库类型和 schema revision。
4. 拉取/构建固定版本镜像并启动；入口自动迁移。不要在多个应用进程同时运行 migration。若已在 GitHub 创建 `v*` Release，可由 `.github/workflows/docker-publish.yml` 构建并推送 `ghcr.io/<owner>/<repo>:<tag>`；该流水线尚未在真实 Release 上验证，未发布时仍可本地构建。
5. 验证 health、登录、物料/库存查询和一个受控的写入流程。
6. 若启动或数据校验失败，停止写入并按备份恢复到上一版本；跨版本备份恢复须确认版本兼容性，当前恢复 CLI 要求备份 `app_version` 与当前软件一致。V0.1.0 的备份应由 V0.1.0 软件恢复后再升级，不能用 V0.2.0 软件直接恢复。

## 8. 当前环境未验证项

- `docker build` 与 Compose 启动：开发环境无 Docker socket 权限，未执行。
- 真实镜像的安全扫描、Trivy/Docker Scout 类检查：未执行。
- Gitea→GitHub 镜像、GitHub Release→GHCR 与 GitHub Pages 发布 workflow：文件已配置，尚未在真实 GitHub 上运行；首次运行结果需补记。
- 真实 Authelia 4.39.28 的登录、退出、映射与拒绝路径已在独立 TLS 实例验证；OpenResty/1Panel 与 Docker 的组合拓扑尚未联调。
- PostgreSQL 模式下 `pg_dump`/`pg_restore`：自动化测试使用 pgserver 提供的 16.2 客户端已验证备份恢复；生产目标服务器版本兼容性仍需核对，镜像安装的 `postgresql-client` 版本以构建基础镜像为准。

配置见 [configuration.md](configuration.md)，备份见 [backup.md](backup.md)，安全见 [security.md](security.md)。
