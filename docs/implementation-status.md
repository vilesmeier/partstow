# PartStow V1.0.0 实现状态

> 历史版本记录：当前开发树为 V1.1.0，见 [V1.1.0 实现状态](implementation-status-v1.1.0.md)。本文保留为 v1.0.0 tag 的验证历史。

> 更新：2026-12-18。本文件记录 V1.0.0 Stable 的实现与验证。**已按维护者授权提交、推送并创建/推送 tag `v1.0.0`；未发布 Docker 镜像或 Release 产物。** 状态分为：已验证（有自动化/实机证据）、部分验证、已实现待外部环境验证、未验证、未实现。完整验收矩阵、命令和未执行项见 [V1.0.0 验收报告](acceptance-v1.0.0.md) 与仓库根目录 `RELEASE_NOTES_v1.0.0.md`；功能 ID 验收状态见 [FEATURES](FEATURES.md) 第 6 节。V0.2.0 记录归档于 [历史状态](implementation-status-v0.2.0.md)。

## 1. 验证基线（2026-12-18 实际执行）

| 检查 | 命令 | 结果 |
|---|---|---|
| 后端静态检查 | `ruff check app tests scripts`、`ruff format --check app tests scripts` | 通过 |
| SQLite 后端全量测试 | `.venv/bin/pytest -p no:warnings`（backend） | **141 passed, 4 skipped**（共 145；跳过为 PostgreSQL 专用迁移/备份测试） |
| PostgreSQL 后端全量测试 | `.venv/bin/pytest --db=postgres -p no:warnings` | **144 passed, 1 skipped**（共 145；跳过为 SQLite 专用备份测试） |
| 迁移 | `tests/test_migrations.py`、`test_workflow_migrations.py`、`test_v1_migrations.py` | SQLite/PostgreSQL：空库升级/回退/再升级、V0.1.0 非空数据升级、V0.2.0 非空数据升级到 `b1e4f7a9c2d3` 通过 |
| 前端类型检查与生产构建 | `npm run build`（frontend） | 通过 |
| 前端单元测试 | `npm test` | **7 个文件、57 tests passed**（新增 v1 endpoints 5 项） |
| 浏览器 E2E | Playwright（真实 SQLite 后端 + 生产构建前端，`--workers=1`） | 最终全量复跑见第 4 节 |
| 性能基准（QA-03） | `scripts/qa_perf.py` | 20,000 物料 / 100,000 流水；验收目标均达标，详见 [performance-v1.0.0.json](qa/performance-v1.0.0.json) |
| 备份恢复演练（QA-03） | `scripts/qa_backup_restore.py`（SQLite 与 `--backend postgres`） | 真实格式 SQLite/PostgreSQL 归档创建 + 隔离恢复 + 各 19 项核对全部通过，详见 [SQLite 报告](qa/backup-restore-v1.0.0.json) 与 [PostgreSQL 报告](qa/backup-restore-postgres-v1.0.0.json) |
| 依赖审计 | `pip-audit -r backend/requirements.lock`；`npm audit --omit=dev` | Python 运行时依赖 0 已知漏洞；前端生产依赖 0 已知漏洞；前端 devDependencies 存在 8 个无上游修复的已知问题（不进入运行镜像） |
| 真实 Provider 验收脚本 | `scripts/qa_provider_live.py --output ../docs/qa/provider-live-v1.0.0.json` | 退出码 2、`not_configured`、`passed: false`；API-02 未验证（缺合法凭据） |
| Compose 配置 | `docker compose -f compose.yaml config -q`、`docker compose -f compose.postgres.yaml config -q`（临时 `.env`） | 通过 |
| Docker 构建/启动 | `docker build -t partstow:1.0.0-local .` | **未执行成功**：`permission denied ... /var/run/docker.sock`；容器启动/健康检查/镜像扫描未在本机执行 |
| 文档构建 | `mkdocs build --strict -d /tmp/partstow-docs` | 通过 |

## 2. V1.0.0 P2 功能状态

| ID | 状态 | 实现与证据 |
|---|---|---|
| API-01 | 已验证 | `external` 模块：Provider 抽象/注册表、统一候选模型、参数标准化、配置/状态、缓存/快照/限流/超时/重试、错误映射；测试 `test_external_api.py`、`test_external_normalize.py` |
| API-02 | 已实现待真实凭据验证 | DigiKey 官方 Product Search API v4 适配器、OAuth2、MPN/SKU/关键词/制造商查询与分页；用受控 HTTP 传输做契约测试。**没有合法凭据，未完成实网验收，不能标记通过** |
| API-03 | 已验证（自动化/后端） | `/external/map`、`/compare`、`/apply`、`/parts`；逐字段/参数确认、空值不覆盖、关键字段确认、revision 冲突、来源记录 `external_data_records`、审计；物料详情 `external_sources`；UI 已实现、构建通过并覆盖回退路径 E2E；真实候选的浏览器并排对比待凭据验证 |
| API-04 | 已验证 | 未配置/禁用/认证失败/超时/DNS/连接/429/5xx/响应异常/空结果/缺失字段；本地业务不中断；错误脱敏与日志断言见 `test_external_api.py` |
| SYS-10 | 已验证 | `api_tokens` 模型/迁移、`ApiTokenService`、Scope 路径+权限双层强制、创建/列表/撤销/过期/禁用/降权、审计、管理与自助界面；`test_api_tokens.py`、`test_v1_security.py`、E2E |
| UI-08 | 已实现并通过构建/回退 E2E | 外部搜索/详情/字段与参数映射/并排对比/逐字段确认/来源记录/系统外部 API 设置/Tokens 页面；`ExternalCandidateSearch.vue`、`ExternalCompareModal.vue`、`ExternalProviderSettings.vue`、`ApiTokensPanel.vue`、`ApiTokensView.vue`；真实供应商候选对比浏览器流程待凭据验证 |
| QA-03 | 部分验证 | 性能基准已执行并记录（5 项目标全部达标）；SQLite 与 PostgreSQL 完整恢复演练通过；双库迁移/回归通过；依赖审计已执行；Docker 镜像构建/启动与镜像扫描未在本机执行（CI 已配置）；独立安全审计/渗透测试未执行 |

## 3. 关键验证记录

- **Token 生命周期与安全**：创建仅返回一次原始令牌；数据库只有 SHA-256 摘要/前缀；列表/审计不含原值；有效 Bearer 请求成功；无 CSRF 也可用；读/写 Scope 越权拒绝；撤销/过期/用户禁用后 401；用户降权后按新 RBAC 执行；Token 不能访问管理、用户、审计、令牌管理、Provider 配置接口；Token 不能绕过附件 Scope；令牌不能放 URL。
- **外部 Provider 与降级**：DigiKey 契约响应标准化（单位、参数、URL、SKU、缺失字段）；不返回价格/币种；精确 MPN/SKU 过滤；关键词分页与缓存；429/超时/DNS/5xx/响应格式错误有限重试与安全错误体；本机限流；未配置/禁用时本地物料、库存与搜索仍可用；凭据不出现在响应、审计或日志。
- **人工确认与来源**：默认不勾选；空值不可覆盖；单位冲突/未映射/类型不匹配/精度超限不可应用；关键字段确认；revision 冲突不修改数据；创建/更新在同一事务写来源记录和审计；不修改现有库存、BOM、采购数据。
- **安全加固**：安全响应头、CSP、无 CORS 通配、请求体超限 413、XLSX 不安全归档路径拒绝、导入列数/行数限制、附件 Scope 隔离；OpenAPI 包含 Bearer/Session 认证、错误信封、CSRF 头和所有新增路径。
- **回归**：V0.1.0/V0.2.0 的物料、参数、库存并发/幂等/回滚、BOM 发布/快照、缺料、采购合并、分批收货、项目领用、导入导出、附件预览、OIDC 测试 IdP、权限、备份恢复测试在 SQLite 与 PostgreSQL 两种矩阵继续通过。
- **迁移**：V0.2.0 非空 SQLite/PostgreSQL 数据库升级到 `b1e4f7a9c2d3` 保留用户、角色、OIDC 身份、物料、参数、库位、批次、结存、流水、项目/BOM、采购/收货、附件与设置；新增表可写入；可回退到 V0.2.0 head。
- **性能**：20,000 物料 / 100,000 流水 / 5 并发读：普通分页 p95 136.6 ms，MPN 搜索 p95 361.8 ms，全局搜索 p95 333.2 ms，流水分页 p95 238.7 ms；500 行 CSV 导入 5.0 s；并发出库仅一个成功且无负库存，并发收货不超收。测试机为 4 vCPU / 13.6 GB 内存，并非 PRD 参考的 2 vCPU / 2–4 GB。
- **备份恢复**：真实 `partstow backup create`/`restore` 分别在 SQLite 与 PostgreSQL（pg_dump custom + pg_restore）隔离环境执行；SQLite 归档 26,550 字节、恢复+验证约 1.74 秒，PostgreSQL 归档 24,304 字节、恢复+验证约 4.20 秒；两种数据库各 30 张表行数一致，管理员/Editor、Token、OIDC 身份、物料/参数、库存、已发布 BOM、采购/收货、附件字节、设置、外部来源均核对通过，恢复后可继续写入。

## 4. 前端与 E2E 验证

- `npm run build`（`vue-tsc --noEmit` + Vite）通过。
- `npm test`：7 个文件、57 个测试通过。
- Playwright 最终全量复跑：**10 passed（真实 SQLite 后端 + 生产构建前端，桌面与 360px 移动端）**，包含原有 4 个 smoke + 2 个 Workflow（桌面/移动）+ 新增 4 个 Stable（API Token、外部 Provider 回退与手工建档、系统外部 API 设置、360px 移动端页面）。命令与环境见验收报告第 13 节；运行环境需要为 Chromium 提供系统库（本机使用 `/tmp/blibs/...` 的 LD_LIBRARY_PATH 与 `/tmp/partstow-playwright` 浏览器）。
- 覆盖缺口：真实供应商候选的并排对比/应用浏览器流程需要真实凭据；外部应用/对比/建档由后端集成测试覆盖。

## 5. 已知限制与发布判断

- **未满足/未执行的发布门禁**：
  - 真实供应商 API 授权与实网验收（API-02）；
  - Docker 镜像构建、容器启动/健康检查与镜像漏洞扫描（本机 Docker 守护进程不可用；CI 已配置）；
  - 真实 Authelia 回归（本版本未重跑，历史记录属于 V0.1.0）；
  - 独立安全审计/渗透测试；
  - 生产主机上的备份恢复演练（本次为隔离合成数据演练）；
  - 许可证未确定；未获维护者授权创建 tag/推送/发布。
- **已知限制**：前端 devDependencies 审计 8 项无上游修复（不进入运行镜像）；Provider 缓存/快照/限流/Token 缓存为单进程内存实现；未实现独立采购收货冲销；P3 功能未纳入。
- **当前判断**：V1.0.0 的 P0～P2 代码、迁移、自动化测试、性能基准、SQLite 恢复演练、前端构建/单测/E2E（无真实供应商凭据路径）和文档已落地；**发布门禁尚未全部关闭，不能标记正式发布或创建 v1.0.0 tag**。需要维护者提供/确认供应商凭据并在具备 Docker 与安全扫描能力的环境完成剩余门禁，或明确批准记录延期项。
