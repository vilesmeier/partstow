# Contributing to PartStow

感谢参与 PartStow 的开发。当前开发树处于 V1.0.0 Stable（P2）开发验收阶段，尚未正式发布；真实供应商 API 凭据、Docker 实机、镜像扫描与安全审计等发布门禁见 [验收报告](docs/acceptance-v1.0.0.md)。许可证确定前，请勿将未授权代码作为可公开再分发的组件。

## 开始之前

阅读 [AGENTS.md](AGENTS.md)、[PRD](docs/PRD.md)、[FEATURES](docs/FEATURES.md)、[ROADMAP](docs/ROADMAP.md)、[ARCHITECTURE](docs/ARCHITECTURE.md)、[V1.0.0 实现状态](docs/implementation-status.md)、[V1.0.0 验收报告](docs/acceptance-v1.0.0.md) 与 [开发指南](docs/development.md)。

## Issue 与 Pull Request

- 使用功能编号和明确任务标题，例如 `[INV-05] 实现批次跨库位原子移库`。
- Issue 描述目标、范围、数据模型/API 影响、验收条件及异常用例。
- 提交小而完整的纵向改动；先在 Issue 中讨论影响业务规则、数据兼容及主要架构的变更。
- 采用 Conventional Commits，例如 `feat(material): add dynamic parameters`。
- PR说明实现内容、关联 Issue、测试命令和结果、迁移影响及剩余风险。截图只用于 UI 验证，不替代业务测试。
- 不提交敏感凭据、用户数据、测试数据库、附件、构建文件。
- 任何 Schema 改动必须附 Alembic migration、双库测试及恢复说明。
- 提交前至少运行 `ruff check`、`ruff format --check`、SQLite 与 PostgreSQL 测试矩阵、Alembic 迁移测试及前端构建/测试；涉及外部 Provider/Token/备份/性能时运行对应脚本；不能把未执行或失败的检查写成通过。
- 外部供应商凭据、API Token 原值、真实数据库、附件和本地构建产物不得提交；外部 Provider 的凭据必须通过环境变量或受保护文件注入。

## 合并及发布

通过当前版本验收、代码审查与相关 CI 后才合并；生产发布按 [版本路线图](docs/ROADMAP.md) 的门禁完成，经维护者批准。未经确认的 P3 功能不纳入 V1.0.0；未经维护者授权不创建 release tag、不推送、不发布镜像。
