# Changelog

本文件记录 PartStow 已实际完成的变更。采用 Keep a Changelog 的基本结构，并遵循 Semantic Versioning。

## [Unreleased]

### Added

- 建立 V0.1.0 后端工程：FastAPI/Pydantic/SQLAlchemy 2.x/Alembic，配置从 `PARTSTOW_*` 读取并严格校验。
- 本地管理员 CLI（`partstow admin create|reset-password`）、Argon2id 密码、数据库会话、HMAC 签名 Cookie、CSRF、登录失败节流、账号启用/禁用。
- 原生 OIDC Authorization Code + PKCE：发现文档、JWKS 验签、issuer/audience/nonce/state 校验、group→role 映射，测试 IdP 覆盖成功与失效路径。
- Admin/Editor/Operator/Viewer 后端 RBAC、用户管理、系统设置与状态接口、密码修改。
- 结构化 JSON 日志、请求 ID、统一错误体、健康存活/就绪检查、审计日志。
- 分类树、参数模板（文本/数值/布尔/枚举）、继承与兼容覆盖、单位族换算、范围与必填校验、现有值/子分类兼容检查。
- 物料档案、内部编号自动生成、MPN+制造商重复候选、标签、封装、多个供应商渠道、批量编辑预览/提交。
- 制造商与供应商独立维护、规范化名称查重、状态与引用保护。
- 库位树、正常/隔离可用性、批次、库存结存、不可变库存流水。
- 手工入库、出库、移库、盘点调整、冲销；固定精度整数记账、条件更新、幂等键、事务回滚、双数据库并发验证。
- 最低库存/缺货状态（仅按正常可用量）、库存历史过滤、仪表盘与全局检索。
- 本地附件上传/授权下载/删除、外部链接、大小与扩展名限制、SHA-256 元数据。
- CSV/XLSX 物料及期初库存导入：字段映射、预览、错误/重复候选、动态参数 `param:<key>` 导入、更新模式、选定行原子提交、任务记录、重复期初文件阻止。
- 物料/库存/流水 CSV/XLSX 导出，保留单位与参数值；参数范围等筛选。
- Vue 3 + TypeScript + Vite + Naive UI 前端，含登录、OIDC 入口、响应式导航、仪表盘、物料、目录、分类/参数、库位、库存操作、附件、导入、系统管理页面。
- 单容器 Dockerfile、SQLite/PostgreSQL Compose（默认命名数据卷与环境变量会话密钥，避免非 root 容器读取 Compose secret 的权限问题）、入口迁移/命令透传、GitHub/Gitea Actions 流水线与 MkDocs 配置。
- `partstow backup create|restore`：SQLite Online Backup 或 PostgreSQL `pg_dump`/`pg_restore`，包含附件与 SHA-256 manifest；双库备份恢复往返自动化测试。
- Alembic 初始迁移与幂等键迁移；SQLite 升级/回退/再升级与 PostgreSQL 空库升级测试。

### Changed

- README、开发、配置、API、安全、部署、备份恢复和用户指南从规划稿更新为当前实现说明，并单独记录未验证/未执行事项。
- OIDC 登录页为未映射账号、禁用账号、发现失败、令牌交换失败、issuer/nonce 等错误显示明确提示。
- 版本路线图 V0.1.0 仍为开发中，不代表已发布；没有创建正式 tag 或发布镜像。

### Security

- 无默认管理员账号/密码；密码、会话令牌、CSRF、client secret 与 OIDC state 不进入日志或审计敏感字段。
- 上传随机存储键、路径清理、类型/大小限制、下载附件鉴权；外链协议与凭据校验且不自动抓取。
- 统一后端权限检查、CSRF 防护与禁用账号会话拦截；测试覆盖越权、附件访问、并发负库存和幂等冲突。

### Known limitations / not executed

- 当前环境无法访问 Docker 守护进程，Docker 镜像构建与 Compose 启动未实际执行。
- 未与 OpenResty、1Panel 或生产 PostgreSQL 实例联调；OIDC 已通过测试 IdP 自动化，并已用真实 Authelia 4.39.28 独立 TLS 实例验证登录、退出、group 映射、未映射/禁用拒绝和 IdP 不可达时本地管理员回退。
- 未执行独立安全审计、依赖漏洞扫描、镜像扫描、正式性能压测（N-01～N-09）或生产环境恢复演练。
- 未实现 V0.2.0（项目/BOM/采购）及以后版本功能；许可证仍待项目所有者确定。
- 未提交 git、未推送、未创建版本 tag 或发布镜像。

### Notes

- 仓库最初的需求与架构规划文档继续作为范围基线保留在 `docs/`；当前实现范围以 [docs/ROADMAP.md](docs/ROADMAP.md) 和 [docs/implementation-status.md](docs/implementation-status.md) 为准。
- V0.1.0、V0.2.0 和 V1.0.0 路线详见 [docs/ROADMAP.md](docs/ROADMAP.md)，不将计划功能写作已发布的变更。
