# ADR-0005 — API Token 与 Scope 授权

日期：2026-12-18　状态：开发树实现

## 背景

SYS-10 要求提供程序化访问 PartStow REST API 的令牌。系统已经使用服务端会话、CSRF 与 RBAC（`material.edit`、`inventory.write`、`bom.write`、`purchase.write`、`system.admin`）。令牌不能成为绕过 RBAC、库存事务、采购状态机或附件授权的捷径。

## 决策

1. **格式与存储**：原始令牌为 `pst_` + 32 字节密码学随机数的 URL-safe 编码（约 256 位熵）。数据库 `api_tokens` 只保存 SHA-256 摘要、前 12 字符展示前缀、名称、所属用户、Scope、创建者、过期时间、最近使用时间与撤销时间。原始令牌只在创建响应出现一次，列表和审计不返回令牌或摘要。
2. **认证方式**：仅接受 `Authorization: Bearer <token>`；不接受 URL 查询参数。令牌请求不要求 CSRF（无 Cookie 会话语义），但若携带 `Authorization` 头则始终按令牌处理，不回退到 Cookie。令牌请求命中受保护接口时仍检查：令牌存在、未撤销、未过期、所属用户为 active、用户当前 RBAC 权限、Scope。
3. **Scope 模型**：
   - 读取：`materials:read`、`inventory:read`、`projects:read`、`purchase:read`、`attachments:read`
   - 写入：`materials:write`、`inventory:write`、`projects:write`、`purchase:write`、`attachments:write`
   - 数据：`data:import`、`data:export`
   写 Scope 与既有权限对应：`materials:write` / `attachments:write` → `material.edit`，`inventory:write` → `inventory.write`，`projects:write` → `bom.write`，`purchase:write` → `purchase.write`。创建令牌时只能请求所属用户当前权限可授予的 Scope；`system.admin` 不可授予任何令牌。
4. **两层强制**：`get_authenticated` 按请求方法/路径族检查令牌 Scope（未知路径默认拒绝，系统管理/用户/审计/令牌管理/认证管理/Provider 配置默认禁止令牌）；`require_permission` 再检查用户 RBAC 权限及对应令牌 Scope。读接口也受读取 Scope 约束。导出使用 `data:export` **加上**被导出资源的读取 Scope；导入使用 `data:import`，并在服务端按导入类型执行原有 RBAC 校验；仪表盘需要四个领域读取 Scope。
5. **生命周期与即时失效**：撤销立即生效；过期按请求时间判断；用户禁用后下一次请求即 401；用户降权后下一次请求按新权限判断。`last_used_at` 最多每 60 秒写回一次，降低读请求写竞争。每用户最多 100 个未撤销令牌。
6. **管理权限**：令牌列表/创建/撤销需 Cookie 会话（不能由令牌调用）。普通用户仅管理自己的令牌；Admin 可查看/管理其他用户的令牌，但创建时仍受目标用户权限限制。管理员可在系统管理页和独立“API 令牌”页操作。`/meta` 暴露 Scope 名称与说明。
7. **审计**：`api_token.create`（名称、所属用户、Scope、过期时间，不含原始令牌）与 `api_token.revoke` 记录到审计日志；外部数据应用、Provider 配置和连接测试也有独立审计动作。
8. **迁移与兼容性**：迁移 `b1e4f7a9c2d3` 新增 `api_tokens` 表；既有会话 Cookie 认证不变。现有接口默认不需要 Scope（Cookie 会话）；Bearer 令牌请求需满足 Scope 规则。开放文档同时声明 `SessionAuth` 与 `BearerAuth`。

## 后果

- 正向：最小权限程序化访问、令牌泄露影响范围可控、与现有 RBAC 和业务规则一致；不需要新增外部依赖。
- 负向：Scope 到路径的映射需要随新增接口维护；遗漏会按“默认拒绝令牌”处理。令牌生命周期与密码修改/角色变更即时联动，但没有刷新令牌机制。
- 残余风险：高熵令牌摘要采用 SHA-256（与现有会话令牌一致）；创建响应若被客户端日志记录仍可能泄露，客户端应妥善保管。未实现按 IP 的令牌速率限制，部署层反向代理可补充。
