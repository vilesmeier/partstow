# PartStow — 备份、恢复与数据迁移

> 状态：V1.2.0 开发树沿用 `partstow backup` CLI 与 `partstow-backup-v1` 格式，已用合成数据重新执行 SQLite/PostgreSQL 真实格式恢复演练：每个后端 20 项检查通过（归档 schema `9e4c2a7b1f63`、app_version 1.2.0；含 BOM 类型/描述/设计版本、版本设计版本/文档、原始供应商字段、稳定身份、版本说明、DNP 与位号展开字段恢复）。`import_templates` 等表结构由迁移测试覆盖；生产发布前仍应在目标主机重跑本演练。报告见 [SQLite](qa/backup-restore-v1.2.0.json) 与 [PostgreSQL](qa/backup-restore-postgres-v1.2.0.json)；V1.1.0 历史报告见 [SQLite](qa/backup-restore-v1.1.0.json) 与 [PostgreSQL](qa/backup-restore-postgres-v1.1.0.json)，V1.0.0 历史报告见 [SQLite](qa/backup-restore-v1.0.0.json) 与 [PostgreSQL](qa/backup-restore-postgres-v1.0.0.json)。当前恢复 CLI 要求备份 `app_version` 与软件版本一致；v1.0.0/v1.1.0 备份需用对应版本软件恢复后再升级到 v1.2.0。**生产主机演练尚未执行**，RPO/RTO 仍是目标而非保证值；恢复前必须停止写入。

## 1. 命令概览

命令需要在正确配置 `PARTSTOW_*` 环境变量的环境中运行。Docker 部署在容器内执行：

```bash
# 创建归档（SQLite 或 PostgreSQL 自动使用当前配置）
partstow backup create --output /data/backups/partstow.tar.gz

# 目标已存在时显式覆盖
partstow backup create --output /data/backups/partstow.tar.gz --force

# 恢复到当前配置的数据库和附件目录
partstow backup restore /data/backups/partstow.tar.gz

# 目标已有数据时显式确认覆盖
partstow backup restore /data/backups/partstow.tar.gz --force
```

在 Compose 中：

```bash
docker compose stop partstow
docker compose run --rm partstow partstow backup create \
  --output /data/backups/partstow.tar.gz
docker compose start partstow
mkdir -p backups
docker compose cp partstow:/data/backups/partstow.tar.gz ./backups/
```

上述命令在停写期间把归档写入持久化卷，再启动服务并复制到宿主机 `./backups/`。镜像入口脚本在收到命令参数时直接执行该命令，不再自动迁移或启动 Web 服务。也可以把宿主机目录挂载到容器，但需确保该目录对容器 UID 10001 可写。

恢复前应停止应用，避免数据库/附件写入。Compose 示例：

```bash
docker compose stop partstow
docker compose cp ./backups/partstow.tar.gz partstow:/data/backups/partstow.tar.gz
docker compose run --rm partstow partstow backup restore \
  /data/backups/partstow.tar.gz --force
docker compose start partstow
```

当前 CLI 不会自动停止应用或创建“恢复前快照”；操作者应先按需保留现有数据。`--force` 会让目标数据库和附件目录被归档内容覆盖，误用会丢失数据。

## 2. 归档格式与一致性

归档为 `.tar.gz`，包含：

```text
manifest.json
database.sqlite              # SQLite 模式
# 或 database.dump          # PostgreSQL 模式（pg_dump custom format）
attachments/<shard>/<key>    # 实际附件文件
```

`manifest.json` 记录：

- 格式版本 `partstow-backup-v1` 与创建它的 PartStow 版本；
- 数据库类型、创建时间、当前 Alembic schema revision；
- 数据库转储文件的 SHA-256；
- 每个附件的相对路径、大小与 SHA-256。

**SQLite** 使用 SQLite Online Backup API 获取数据库一致性快照。**PostgreSQL** 使用 `pg_dump --format=custom` 生成一致性导出；需要与数据库服务器兼容的 `pg_dump`，官方 Docker 镜像安装 `postgresql-client`。服务端不依赖 Redis 或对象存储。

恢复流程先校验归档路径、manifest、数据库文件与每个附件的 SHA-256，再校验目标状态，最后替换数据库并恢复附件。附件文件不保存在数据库中；备份归档包含它们，但数据库与文件系统之间不是同一事务。**为了保证数据库和附件对应同一时点，应在停写窗口执行备份**；仅在无人写入时，数据库快照加附件复制才构成真正一致的恢复点。

归档不包含应用会话密钥、OIDC client secret、外部 Provider API 凭据、`PARTSTOW_*` 配置或外部备份系统凭据，必须单独备份并保护（API Token 的摘要和元数据位于数据库，随数据库备份恢复；原始 Token 不会重新显示）。不要将归档提交到 Git；它可能包含账号哈希、审计日志和业务附件。归档默认包含所有应用表（包括角色、用户、身份、设置、审计、幂等记录、导入任务元数据、库存流水、项目/BOM、采购需求/订单/分配、收货、替代关系、API Token、外部来源记录）；上传导入原文件与 `.tmp` 临时上传不纳入归档。

## 3. SQLite

- 数据库文件由 `PARTSTOW_DATABASE_URL` 指定；默认 `/data/db/partstow.db`。
- 备份由 SQLite 自身的一致性备份 API 生成，不依赖简单复制正在写入的主文件。
- 恢复在停写后替换数据库文件（含清理 WAL/SHM 文件）并恢复附件；之后重新启动应用即可。
- 当前恢复 CLI 要求归档中的 `app_version` 与当前软件版一致；版本不一致会拒绝恢复，避免把旧 schema 直接带入新版本。V0.1.0/V0.2.0/V1.0.0/V1.1.0 备份应使用对应版本软件先恢复，再按版本升级流程迁移到 V1.2.0；不能用 V1.2.0 软件直接恢复旧版本备份。

## 4. PostgreSQL

- 备份使用 `pg_dump`，恢复使用 `pg_restore --clean --if-exists --single-transaction --exit-on-error`。目标数据库必须已存在且账号具有相应 schema 创建/覆盖权限。
- 连接串使用当前 `PARTSTOW_DATABASE_URL`（SQLite/PostgreSQL 均从应用配置读取）。PostgreSQL 的 `psycopg` 驱动名前缀会转换为标准 `postgresql://` 传给客户端工具。
- 备份不包含数据库角色/权限对象（`--no-owner --no-privileges`）；目标实例的数据库和账号由部署者管理。
- 恢复会重建应用对象；不会创建数据库本身。切换数据库 DSN 或从 SQLite 切换 PostgreSQL 仍需显式数据迁移流程，当前版本未提供一键跨库迁移。

## 5. 附件

- 归档包含 `PARTSTOW_DATA_DIR/attachments/` 下的文件（排除 `.tmp`）；每个文件带 SHA-256。
- 恢复后附件路径与数据库 `storage_key` 保持不变；目标附件目录先按归档内容替换。恢复前应停止上传等写入。
- 数据库与文件系统的一致性窗口：归档顺序先数据库、再附件。严格一致性要求停写；应用运行中备份可能遗漏备份开始后上传的文件，或包含尚未被数据库引用的新文件，因此建议使用停写窗口并检查 manifest 与业务记录。
- 单个附件删除在数据库中解除引用后再删文件；备份不负责清理历史孤立文件。

## 6. 手动/外部备份与恢复

如果使用 Backrest/Restic 或云对象存储保护 `/data`：

1. 覆盖整个 `/data`（数据库、附件、导入文件）和必要的受保护配置（会话密钥、OIDC secret）。
2. 备份前停写或确认应用/数据库支持一致的在线备份；不要只复制正在写入的 SQLite 主文件而遗漏 WAL。
3. 对 PostgreSQL 使用 `pg_dump`/备份工具的一致性导出。
4. 定期在独立测试实例恢复，并核对数据库结构版本、记录数、结存/流水、附件哈希、账号权限和登录。

`partstow backup` 输出可继续放入主机级备份方案（如 Restic）中；归档不是唯一备份策略。

## 7. 恢复验证清单

- [ ] 软件版本、数据库 schema、配置与认证密钥匹配。
- [ ] 数据库与附件清单完整；附件哈希校验通过。
- [ ] 物料、分类、库位、批次、结存、流水、导入任务与流水来源可核对。
- [ ] 项目、BOM 版本/行/快照、采购需求/订单/分配、收货记录与替代关系可核对。
- [ ] 管理员与 OIDC 身份仍可按原权限登录。
- [ ] API Token 元数据/前缀仍存在，已保存的原始 Token 仍可用于受保护请求（仅在身份仍有效时）。
- [ ] 外部数据来源记录（Provider、外部 ID、查询/应用时间、应用字段）可核对。
- [ ] 模拟入库/出库/移库/冲销及附件下载正常。
- [ ] 恢复耗时与可接受数据丢失窗口得到记录。
- [ ] 恢复完成后再次生成备份并确认新备份可恢复。

## 8. 当前已执行的验证

- 自动化测试 `tests/test_backup.py`：
  - SQLite：创建含物料、结存、附件、项目/BOM、采购需求/订单、API Token 和外部来源记录的数据，生成归档，恢复到新数据目录与新数据库，核对各表计数/结存/附件文件、恢复后管理员登录与 Token 认证，并在无 `--force` 时拒绝覆盖已有目标。
  - PostgreSQL：使用嵌入式 PostgreSQL 16.2 及配套 `pg_dump`/`pg_restore` 做同类往返恢复（仅在 `--db=postgres` 测试矩阵执行）。
- `tests/test_migrations.py` 验证 SQLite 升级/回退/再升级与 PostgreSQL 空库升级到当前 head `9e4c2a7b1f63`；`tests/test_workflow_migrations.py` 验证真实 V0.1.0 schema + 非空数据升级；`tests/test_v1_migrations.py` 验证真实 V0.2.0 schema + 非空数据升级到 V1.0.0（`b1e4f7a9c2d3`），再升级到 V1.1.0 head `d5f8a2c9e1b7`，以及 V1.1.0 非空数据（含 API Token/外部来源/AI/Webhook 记录）继续升级到 V1.2.0 head `9e4c2a7b1f63` 并回退，核对用户/角色/OIDC 身份、物料/参数、库存、项目/BOM/版本说明/DNP/子 BOM 列、采购/收货、附件、设置与新增表。
- 独立恢复演练（V1.2.0，2026-12-19）：`backend/scripts/qa_backup_restore.py` 使用真实 `partstow backup create` 生成归档（schema `9e4c2a7b1f63`，app_version 1.2.0），SQLite 归档 29,515 字节、创建约 0.78 秒；全新数据目录恢复 0.77 秒 + 验证 1.31 秒（合计约 2.08 秒），报告 [qa/backup-restore-v1.2.0.json](qa/backup-restore-v1.2.0.json)。PostgreSQL（`--backend postgres`，嵌入式 PostgreSQL 16.2 + pgserver `pg_dump`/`pg_restore`）：归档 27,293 字节、创建约 0.96 秒；全新数据库/数据目录恢复 1.75 秒 + 验证 1.40 秒（合计约 3.15 秒），报告 [qa/backup-restore-postgres-v1.2.0.json](qa/backup-restore-postgres-v1.2.0.json)。两者各核对 20 项检查（行数、归档版本/schema、管理员登录、Token、物料/参数、流水、项目/BOM 发布、v1.2 工程属性/版本字段/原始供应商字段/稳定身份/版本说明/DNP/位号展开、采购收货、附件、设置、角色、外部来源、OIDC 身份及恢复后继续业务）；AI/Webhook 表在演练数据中为空，未覆盖其业务数据内容恢复；数据为合成小数据集，不能外推大规模生产数据。V1.1.0/V1.0.0 历史报告保留在 [V1.1.0 SQLite](qa/backup-restore-v1.1.0.json) / [V1.1.0 PostgreSQL](qa/backup-restore-postgres-v1.1.0.json) / [V1.0.0 SQLite](qa/backup-restore-v1.0.0.json) / [V1.0.0 PostgreSQL](qa/backup-restore-postgres-v1.0.0.json)。
- 以上是开发自动化测试/隔离演练，不替代生产主机上的真实恢复演练。RPO ≤ 24h、RTO ≤ 2h 仍为设计目标；实际 RPO 取决于备份频率，实际 RTO 取决于数据量、硬件与恢复流程。备份保留周期、加密与异地保存策略需项目所有者确定。

参见 [deployment.md](deployment.md)、[configuration.md](configuration.md) 与 [security.md](security.md)。
