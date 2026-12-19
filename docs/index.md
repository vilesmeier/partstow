# PartStow Documentation

> 当前文档描述 V1.2.0 BOM Engineering 开发树状态（基于 tag `v1.1.0`、版本号 1.2.0）：**已提交并推送 `main` 并创建/推送 tag `v1.2.0`；未发布镜像/Release**；Docker 镜像构建/容器启动、真实供应商/AI Provider 凭据联网验收、真实 Authelia 与目标 MCP 客户端兼容性、镜像扫描和独立安全审计仍待目标环境/维护者确认。以 [V1.2.0 实现状态](implementation-status-v1.2.0.md) 和 [V1.2.0 验收报告](acceptance-v1.2.0.md) 为准区分已完成、部分完成与未验证事项；V1.1.0/V1.0.0/V0.2.0/V0.1.0 记录保留为历史基线。

## 产品与计划

- [PRD：产品需求文档](PRD.md)
- [FEATURES：功能编号及验收标准](FEATURES.md)
- [ROADMAP：版本路线图](ROADMAP.md)
- [V1.2.0 需求文件](PartStow-v1.2.0-Requirements.md)
- [V1.2.0 实现状态](implementation-status-v1.2.0.md)
- [V1.2.0 验收报告](acceptance-v1.2.0.md)
- [V1.1.0 需求增补](PartStow-v1.1.0-Requirements.md)
- [V1.1.0 实现状态](implementation-status-v1.1.0.md)
- [V1.1.0 验收报告](acceptance-v1.1.0.md)
- [V1.1.0 实施计划](superpowers/plans/2026-12-18-v1.1.0-intelligence-connectivity.md)
- [V1.0.0 实现状态](implementation-status.md)
- [V1.0.0 验收报告](acceptance-v1.0.0.md)
- [V1.0.0 实施计划](superpowers/plans/2026-12-18-v1.0.0-stable.md)
- [V0.2.0 实现状态（历史归档）](implementation-status-v0.2.0.md)
- [V0.2.0 实施计划](superpowers/plans/2026-12-18-v0.2.0-workflow.md)
- [V0.1.0 实现状态（历史归档）](implementation-status-v0.1.0.md)
- [V0.1.0 实施计划](superpowers/plans/2026-12-18-v0.1.0-foundation.md)

## 设计与开发

- [ARCHITECTURE：架构、数据模型与事务](ARCHITECTURE.md)
- [ADR-0001：主要架构决策](decisions/ADR-0001.md)
- [ADR-0002：V0.1.0 实现决策](decisions/ADR-0002-v0.1.0-implementation.md)
- [ADR-0003：V0.2.0 Workflow 实现决策](decisions/ADR-0003-v0.2.0-workflow.md)
- [ADR-0004：外部物料 Provider 适配层与人工确认](decisions/ADR-0004-external-material-providers.md)
- [ADR-0005：API Token 与 Scope 授权](decisions/ADR-0005-api-tokens-and-scopes.md)
- [ADR-0006：可选 AI 能力与 AI 候选流程](decisions/ADR-0006-ai-intelligence.md)
- [ADR-0007：只读 MCP 与事务型 Webhook](decisions/ADR-0007-mcp-and-webhooks.md)
- [ADR-0008：BOM 工程化](decisions/ADR-0008-bom-engineering.md)
- [REST API](api.md)
- [认证、权限与安全](security.md)
- [开发指南与测试矩阵](development.md)

## 使用与运维

- [用户指南](user-guide.md)
- [部署与运行](deployment.md)
- [配置参考](configuration.md)
- [备份、恢复及数据迁移](backup.md)

仓库首页、Agent 规范、贡献指南和变更记录位于仓库根目录。
