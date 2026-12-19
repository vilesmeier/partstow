# PartStow — AI 开发 Agent 工作规范

## 项目目标与基本约束

PartStow 是独立开发的轻量级自托管硬件物料、库存、BOM 和采购管理系统，面向个人及小型科研团队。阅读 [README.md](README.md) 了解定位。

强制遵循：

- SQLite 默认、PostgreSQL 可选；核心功能两库一致。
- 默认单 Docker 应用容器，同源前后端；本地附件。
- 模块化单体，Python/FastAPI + Vue 3/TypeScript 为架构基线；未经批准不更换主要技术栈，不增加强制 Redis、MinIO、消息队列、微服务。
- 原生 OIDC + 本地管理员 + 后端 RBAC。
- 首版范围仅 P0～P2；v1.1.0 的 MCP/Webhook/AI 与 v1.2.0 的 BOM Engineering 增量由明确需求/任务范围授权（见下方当前阶段与需求文档）；采购不记录价格、金额和成本；不实现条码、二维码、扫码、标签打印，不扩展为 ERP/MRP。
- 面向真实业务，不将 mock 数据、空壳 API 或未测试的页面标记为完成。

## 工作前阅读顺序

1. 本文件。
2. [docs/PRD.md](docs/PRD.md)：已确认需求、范围与业务规则。
3. [docs/FEATURES.md](docs/FEATURES.md)：功能 ID、优先级、前置依赖及验收。
4. [docs/ROADMAP.md](docs/ROADMAP.md)：版本门禁和当前开发范围。
5. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 与相关 [ADR](docs/decisions/ADR-0001.md)。
6. 任务对应的 API、安全、开发或运维文档。

发现冲突时：用户明确指示和已确认 PRD 优先，功能清单定义验收，架构和 ADR 约束实现。涉及范围、安全、兼容性、不可逆数据变更的冲突应向项目所有者提出，不静默修改既定需求。

## 开发流程

1. 查看 Git 状态、现有目录、相关代码和测试，识别真实实现状态，不覆盖用户已有工作。
2. 选择当前版本的一个或一组明确关联 Issue，确认功能 ID 与验收标准。
3. 说明改动范围、数据模型、接口、事务边界和测试计划；给出可运行纵向切片。
4. 实现后端规则与必要迁移、API、前端及测试；保持前后端契约一致。
5. 执行适用的静态检查、单元测试、SQLite/PG 集成测试及 E2E；如环境限制导致未执行，明确列出。
6. 更新相关文档、功能状态和 CHANGELOG；不要提前宣告已发布。
7. 总结改动、验证结果、风险及剩余事项。

当前阶段是 V1.2.0 BOM Engineering（基于 tag `v1.1.0`，版本号 1.2.0）：维护者已提供 [V1.2.0 需求文件](docs/PartStow-v1.2.0-Requirements.md)，并按 BOM-01～BOM-14、UI-10、QA-05 实施 BOM 工程档案/复制、明细编辑/批量/位号/DNP、多级 BOM/树、递归展开与异常限制、版本生命周期/复制/归档、版本差异与影响、EDA 模板与增量导入、物料/子 BOM Where-used、多根备料分析、采购来源协同、多形态导出，以及 AI/MCP/Webhook 协同；**已按授权提交并推送 `main` 并创建/推送 tag `v1.2.0`，未授权正式发布**，未发布 Docker 镜像或 Release 产物。P3 范围之外的扩展仍须单独确认。真实供应商/AI Provider 凭据、Docker 实机验证、真实 Authelia 与目标 MCP 客户端兼容性、镜像扫描和安全审计未完成前不得把对应功能标记为验收通过，也不得宣称正式发布镜像或 Release；功能状态以 [docs/FEATURES.md](docs/FEATURES.md)、[docs/implementation-status-v1.2.0.md](docs/implementation-status-v1.2.0.md)、[docs/acceptance-v1.2.0.md](docs/acceptance-v1.2.0.md) 与 [docs/PartStow-v1.2.0-Requirements.md](docs/PartStow-v1.2.0-Requirements.md) 为准，v1.1.0/v1.0.0 历史记录保留。

## 代码和数据规则

- API Router 只承担请求验证、授权和应用服务调用；业务规则在服务/领域层实现。
- 模块通过公开服务接口协作；所有库存修改经过 Inventory Service。
- 结存变动、库存流水及业务关联记录同事务；并发条件更新/锁防负库存；关键写操作具有幂等性。
- 固定精度数量；明确单位；禁止使用二进制浮点记账。
- 不直接删除有历史引用的档案；历史流水更正使用冲销；已发布 BOM 不可原地修改。
- 数据库结构修改必须附 Alembic 迁移和双库测试。
- 不能通过 HTTP API 直接通用修改库存结存及历史流水。
- 使用明确类型、稳定 UUID、受控排序和分页；API 返回统一的错误体与 request_id。
- 敏感配置、实际数据库、附件、Token、密码不得提交到仓库。
- 外部供应商 API 凭据只从服务端环境变量/受保护文件读取；不得写入数据库明文、API 响应、日志、前端或镜像；外部候选应用必须经过人工确认并记录来源，不得保存价格/币种/成本，不得自动创建/覆盖参数模板。
- API Token 只保存摘要；Token 权限必须是所属用户当前 RBAC ∩ Scope；Token 不得访问系统管理/用户/审计/令牌管理/Provider 配置接口，也不得放入 URL。
- 避免前端业务规则重复分叉；统一组件及服务调用，服务端是最终权限与业务校验来源。
- 新依赖应说明用途、安全、维护状态和锁定版本；所有新增配置项同步更新配置文档。
- AI/MCP/Webhook 为可选模块：AI 默认关闭且凭据只在服务端配置；MCP 默认关闭且只读；外部故障不得阻断本地核心业务。AI 输出必须经 Schema 校验并保留来源/证据，所有正式写入必须人工确认；AI/MCP 不直接执行 SQL、文件或任意业务写入。
- MCP 复用现有用户/RBAC/API Token/Scope/审计，但不能宣称为完整标准 OAuth；每次工具/资源调用重新校验 Token 与权限；Webhook 签名密钥加密存储、只在创建/轮换响应显示一次，不得进入日志/普通查询；投递使用事务型 Outbox 且不得放在库存/收货事务中。
- 数据库变更（v1.2.0 head `9e4c2a7b1f63`；v1.1.0 head `d5f8a2c9e1b7`）必须附带 SQLite/PostgreSQL 升级测试；不得破坏 v1.1.0/v1.0.0 数据和附件/权限。当前 v1.2.0 已提交并推送 `main` 并创建/推送 tag `v1.2.0`；未发布镜像/Release。

## 验证与文档

- 完成定义：验收标准通过、对应测试通过、迁移与文档同步、错误及权限处理完备。
- 审查真实测试输出，不将未执行或失败测试描述为通过。
- 避免引入与当前 Issue 无关的大规模重构。
- 修改用户可见行为同步更新 [user-guide](docs/user-guide.md)；API 更新同步维护 OpenAPI；部署、认证与存储更新相应文档。
- 架构变更记录 ADR；不擅自选定许可证或未经授权的外部供应商 API。
- 版本和命名统一 PartStow，仓库名 partstow，环境变量前缀 PARTSTOW_。

## 提交建议

采用 Conventional Commits，例如 `feat(inventory): implement atomic stock transfer`。Issue 使用功能编号，如 `[INV-05]`。避免将真实凭据、编译产物、本地数据库、测试附件和临时数据提交仓库。提交、推送及正式发布根据用户授权执行。
