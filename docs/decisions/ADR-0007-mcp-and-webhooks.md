# ADR-0007 — 只读 MCP Server 与事务型 Outbox Webhook

日期：2026-12-18　状态：开发树实现（未授权发布）

## 背景

v1.1.0 要求在不引入强制消息队列/微服务的前提下，为外部 MCP 客户端提供真实只读业务数据访问，并通过 Webhook 可靠通知业务事件。认证需复用现有用户、RBAC、API Token 与审计；Webhook 不能阻塞库存/收货事务，不能被用于 SSRF，且重启后待投递事件可恢复。

## 决策

1. **MCP 使用官方 Python SDK 的 Streamable HTTP 传输**：使用 `mcp==1.30.0` 的 FastMCP/Streamable HTTP，挂载为独立的 `/mcp`（同时接受 `/mcp/`）端点。模块可独立启用/关闭，默认关闭（`PARTSTOW_MCP_ENABLED=false` 且管理员配置可覆盖）。不使用 stdio 作为主部署方式；不实现 MCP Client 或任意外部工具调用。
2. **MCP 认证采用兼容的 API Token Bearer**：只接受 `Authorization: Bearer <PartStow API Token>`；不在 URL 中传 Token。每次 HTTP 请求与每次 Tool/Resource 调用都重新执行 Token 校验（存在、未撤销、未过期、用户 active、当前角色权限、Scope）。不宣称完整 OAuth discovery/issuer/audience 流程；仅支持能配置自定义 Bearer 头的客户端，OAuth-only 客户端需要网关或未来实现。Authelia 与目标客户端真实兼容性必须在目标环境验证。
3. **只读工具面**：只注册 17 个只读 Tools、5 个 Resources 模板与 5 个科研工作流 Prompts。Tools 和 Resources 使用同一权限包装并写审计，Prompts 不包含业务数据或凭据。Tool 返回真实服务数据，不提供数据库/SQL、文件读取、命令执行、物料/库存/BOM/采购写入或删除；不开放任意写入 MCP Tool。工具输入/输出使用明确结构和单位，支持分页（上限 50）、响应大小约束。
4. **请求面防护**：MCP 端点使用最大请求体限制、按 Token 的每分钟速率限制、并发信号量、活跃用户/Token 重新校验、工具调用审计（工具、身份、时间、结果、request_id，不记录凭据/完整敏感数据）和 SDK DNS rebinding/Host 校验。MCP 管理员状态/开关端点仅系统管理员可访问，Token 不能访问管理配置。
5. **Webhook 采用事务型 Outbox**：业务服务在业务事务内调用 `publish_event`，只为匹配的 active 订阅创建事件与待投递记录；事务回滚不产生有效事件。HTTP 发送由应用内 Worker 在独立事务中认领/发送/更新状态，业务事务不等待外部请求。Worker 以条件更新/锁 Lease 认领，支持重启恢复、有限指数退避、永久/临时错误区分、手工重发与投递历史。
6. **事件模型与至少一次语义**：事件信封包含 `event_id`、`event_type`、`schema_version`、`occurred_at`、`object_type`、`object_id`、`request_id` 与业务数据；接收端按 `event_id` 去重。支持 material.created/updated、inventory.received/issued、inventory.low_stock/stock_recovered（仅低库存状态阈值变化，持续低库存不重复）、bom.published、purchase.ordered/received/closed。重试/手工重发只重发原始事件，不重新执行原业务。
7. **Webhook 签名与密钥**：使用 HMAC-SHA256，签名头 `X-PartStow-Signature: sha256=<hex>`，被签内容为 `X-PartStow-Timestamp + "." + 原始请求体字节`，并发送事件 ID/类型/时间戳。签名密钥使用由 `PARTSTOW_SECRET_KEY` 派生的 Fernet 密钥加密保存在数据库；普通响应只返回 `has_secret`，创建/轮换时仅返回一次明文。签名密钥不写日志/错误信息；更换应用密钥后既有加密密钥无法解密，需要管理员重新设置/轮换订阅密钥。
8. **SSRF 防护**：仅允许 `http`/`https`，禁止内嵌凭据/fragment；端口受 `PARTSTOW_WEBHOOK_ALLOWED_PORTS` 限制（默认 80/443/8080/8443）；创建、更新、测试和每次投递时解析域名并拒绝私有/回环/链路本地/保留/组播地址，不跟随重定向；内网目标必须由管理员明确加入 `PARTSTOW_WEBHOOK_ALLOWED_HOSTS`。这是受控白名单而非开放私网。DNS rebinding 在检查与连接之间仍存在残余窗口，部署层应限制出站网络作为纵深防御。
9. **迁移与运行**：`d5f8a2c9e1b7` 新增 Webhook 表与索引。Worker 是进程内受控线程，不引入 Redis/消息队列；多进程部署时通过数据库条件认领/Lease 避免无控制重复认领，但本版本默认单容器/单进程。投递保留期可配置（默认 30 天）。

## 后果

- 正向：MCP 复用现有认证/Scopes/服务，不需要单独账号系统；Webhook 与业务事务具有一致的事件边界，可降级、可运维；无需新基础设施。
- 负向/限制：MCP 不是完整 OAuth Resource Server，商业客户端的 OAuth 自动发现可能无法直接使用；工具列表对所有持有有效 Token 的客户端可见（调用时按 Scope 拒绝，需在文档说明）；Webhook 至少一次语义要求接收端基于 event_id 去重；DNS rebinding 需网络层配合；真实 Authelia/目标客户端/真实接收端（如 ntfy）未在本环境验证。

## 相关文档

[需求文档](../PartStow-v1.1.0-Requirements.md)、[架构](../ARCHITECTURE.md)、[安全](../security.md)、[API](../api.md)、[配置](../configuration.md)、[用户指南](../user-guide.md)。
