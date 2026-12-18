# PartStow — 认证、权限与安全

> 状态：V1.0.0 Stable 已在开发树实现以下控制并通过自动化测试；尚未进行独立安全审计或渗透测试。真实 Authelia 4.39.28 历史验证仅见于 V0.1.0 记录，本版本未重跑；Docker/OpenResty/1Panel 生产拓扑、真实供应商 API 和镜像漏洞扫描仍未在本环境完成。

## 1. 已实现的认证与会话控制

- **本地账号**：没有公开注册入口。管理员通过受保护的用户管理接口创建本地账号；初始管理员通过 `partstow admin create` 创建，无默认用户名/密码。密码使用 Argon2id 哈希，策略为至少 12 个字符、最多 256 个字符且不得等于用户名。
- **会话**：登录成功后创建数据库 `user_sessions` 记录，浏览器仅保存随机令牌的 HMAC 签名 Cookie（`partstow_session`），数据库保存令牌的 SHA-256 摘要。Cookie 为 HTTP-only、`SameSite=Lax`，HTTPS 公开地址下自动带 `Secure`；会话有过期时间。
- **CSRF**：会话保存独立 CSRF token；所有非安全 HTTP 方法（POST/PATCH/PUT/DELETE）必须带 `X-CSRF-Token`。API 层的受保护路由统一检查，不依赖前端隐藏按钮。
- **禁用账号**：管理员禁用账号时删除其所有会话；会话解析同时检查用户状态，禁用账号不能再访问或写入。
- **登录节流**：按用户名+客户端地址在进程内记录失败次数，超过阈值后返回 429 与 `Retry-After`。该节流不跨进程共享；当前默认单进程部署。使用多 worker 时需改用共享存储，否则各 worker 独立计数。
- **密码修改**：当前用户改密时会话保留、其他会话撤销；管理员重置他人密码会撤销目标用户所有会话。
- **本地管理员恢复**：`partstow admin reset-password` 仅允许重置具有 Admin 角色的现有账号；OIDC 故障时本地 Admin 仍可独立登录。
- **API Token**：`pst_` 前缀 + 256 位密码学随机数；数据库只保存 SHA-256 摘要、前缀和元数据，原始令牌只在创建时返回一次。仅接受 `Authorization: Bearer <token>`，不接受 URL 查询参数；Token 请求不需要 CSRF，但不会回退到 Cookie 认证。每次请求检查令牌未撤销、未过期、所属用户 active、用户当前 RBAC 权限与 Scope。撤销、过期、用户禁用/降权在下一次请求立即生效。令牌不能访问 `/settings`、`/users`、`/audit-logs`、`/api-tokens`、Provider 配置/测试与认证管理接口；`system.admin` 不可授予令牌。每用户最多 100 个未撤销令牌。

## 2. OIDC

- 使用 Authorization Code + PKCE（S256）和发现文档；验证签名（JWKS）、issuer、audience、有效期、state、nonce 与可选 `azp`。
- `state`、`nonce`、PKCE verifier 与 redirect URI 在服务端短期存储，state 使用一次后删除；浏览器侧 state Cookie 经 HMAC 签名并与回调 state 绑定。
- 身份唯一键为 `(issuer, subject)`；不按邮箱、用户名或显示名自动合并本地账号。OIDC 新用户的本地用户名由 `preferred_username`/邮箱/`subject` 构造并避免冲突。
- OIDC 登录必须匹配管理员配置的 group→role 映射；未映射用户被拒绝，不获得默认角色。
- 禁用 OIDC 用户不能登录，也不能继续写入。
- client secret 只从环境变量或受保护文件读取，不进入日志、API 响应或前端 bundle。
- 登录成功跳回 `PARTSTOW_BASE_URL/`；失败跳回 `/login?oidc_error=<短错误码>`，不把 ID Token 或详细异常返回给浏览器。
- 退出登录删除 PartStow 会话；如果发现文档提供 `end_session_endpoint`，响应返回用于 RP 发起退出的 URL（当前未传 `id_token_hint`）。

## 3. 权限矩阵

后端按角色强制矩阵，不信任前端隐藏菜单：

| 角色 | 查看/搜索 | 物料编辑 | 库存写入 | BOM/采购 | 系统管理 |
|---|---|---|---|---|---|
| Admin | 是 | 是 | 是 | 是 | 是 |
| Editor | 是 | 是 | 是 | 是 | 否 |
| Operator | 是 | 否 | 是 | 只读 | 否 |
| Viewer | 是 | 否 | 否 | 只读 | 否 |

当前权限常量为 `material.edit`、`inventory.write`、`bom.write`、`purchase.write`、`system.admin`。Admin/Editor 拥有 BOM/采购写权限；Operator 只拥有库存写入（可执行项目领用），Viewer 只读。导入按类型额外检查：物料导入需要 `material.edit`，期初库存导入需要 `inventory.write`，BOM 导入需要 `bom.write`。所有读取接口要求已登录的有效账号。API Token 另有 Scope（`materials:read/write`、`inventory:read/write`、`projects:read/write`、`purchase:read/write`、`attachments:read/write`、`data:import/export`），请求必须同时满足路径族 Scope 与权限对应 Scope；导出另需被导出资源的读取 Scope，仪表盘需要四个领域读取 Scope；Token 不能扩大所属用户权限，不能绕过库存事务、采购状态机或附件授权。读取接口同样受读取 Scope 限制。

## 4. 数据库与业务控制

- 库存写入只能经过 Inventory Service；无 HTTP 通用修改结存/历史流水接口。
- 结存、流水、幂等记录和业务来源在同一事务提交；出库使用带数量条件的原子更新，SQLite/PostgreSQL 均有并发测试。并发冲突或短暂数据库锁使用有限重试。
- 数量使用标度整数，禁止二进制浮点记账；参数单位在同一 unit family 内换算并校验范围。
- 采购分批收货与 Inventory Service 同事务；订单行数量在订单锁下校验并更新，SQLite/PostgreSQL 均有并发不超收测试。收货支持 `Idempotency-Key`，失败整体回滚；拒收只写收货行，不改变库存或有效收货。
- 已完成的库存流水不提供更新/删除接口，只能通过冲销生成关联的新流水；一条原流水最多冲销一次，冲销流水不能再冲销。
- 带采购收货关联的流水不能通过通用冲销接口处理，以免库存与订单有效收货数量分叉；独立采购收货更正流程尚未实现。
- 历史引用的物料有删除保护（含 BOM 行、采购需求/订单行、替代关系）；有采购引用的物料不能改变基础单位/精度；被采购订单引用的供应商渠道不能删除。有库存的库位不能停用或改变可用性；有库存的批次不能归档。
- BOM 版本发布后锁定，修改通过新版本；发布版本保留原始行、位号和参数快照。已发布版本、已确认收货行和历史流水不提供通用修改/删除接口。
- 物料编辑使用 `revision` 乐观锁；盘点使用 `expected_revision`，失败时返回当前 revision 和数量供重新确认。
- 关键库存接口接受 `Idempotency-Key`：同键同请求重放已存结果，同键不同请求返回 409；幂等记录业务事务同时提交。幂等键可选，Web 前端在每次库存写入时发送并支持重试复用。

## 5. 文件与附件

- 附件存储在 `PARTSTOW_DATA_DIR/attachments/`，随机 storage key 分片保存，不使用用户文件名作为路径；下载通过需登录的接口，不直接暴露静态附件目录。
- 上传限制单文件大小与扩展名白名单；文件名仅作为受限的显示元数据，去除路径和控制字符。
- 文件先写临时文件、校验后移动到随机路径，再与数据库记录同一顺序处理；数据库失败时清理已写文件。删除先提交数据库解除引用，再删除文件。
- 文件默认以 `Content-Disposition: attachment` 下载；图片/PDF 预览仅由 `/attachments/{id}/preview` 提供，且每次请求根据实际字节重新识别 PDF 或受支持光栅图片，不信任扩展名或上传 MIME。非安全类型和外链返回不支持预览，不内联渲染。预览响应使用实际检测 MIME、`Content-Disposition: inline`、`X-Content-Type-Options: nosniff`、受限 `Content-Security-Policy` 与 `Cache-Control: private, no-store`。
- 外链只接受 http/https、禁止 URL 内嵌凭据，服务端不自动抓取（降低 SSRF 风险）；前端打开外链仍应按不可信内容对待。
- XLSX 导入在 openpyxl 读取前检查 ZIP 归档：拒绝绝对路径/`..`/反斜杠成员、条目数超过 2000 或解压总大小超过 128 MiB（或配置上传上限的 20 倍，取较大者）；读取时按行限制，最多 256 列并受 `PARTSTOW_IMPORT_MAX_ROWS` 限制，避免压缩炸弹和资源耗尽。
- 请求体在解析前按 `Content-Length` 预检查（上传上限 + 1 MiB，至少 5 MiB），明显超大请求返回 413 `payload_too_large`；流式无长度请求仍依赖各上传/导入大小限制。
- 应用响应带全局安全头：`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、`Permissions-Policy`、`Cross-Origin-Opener-Policy: same-origin`、`X-Permitted-Cross-Domain-Policies: none` 和全局 CSP（`default-src 'self'`，禁止对象与框架嵌入；Swagger UI 使用隔离的较宽松 CSP）。HTTPS `PARTSTOW_BASE_URL` 下响应附带 HSTS。API 响应 `Cache-Control: no-store`。未启用 CORS 通配，跨域读取不被允许。

## 6. 日志、错误与配置

- 结构化 JSON 日志包含 request id、方法、路径、状态与耗时；不记录请求体、Cookie、Authorization、密码、令牌、client secret 或解密材料。
- 统一错误体包含 `code/message/details/request_id`；未处理异常只返回通用 500，详细堆栈仅写服务端日志。
- 请求 ID 接受合法格式的外部头，否则生成；响应与错误体共用。
- 配置在启动时校验；密钥不满足长度/互斥规则时拒绝启动；`status/settings` 接口不返回密钥值。
- 供应商凭据只从环境变量/受保护文件读取，不保存明文、不在 API 响应、审计或日志中返回；Provider 错误只记录 Provider、安全错误类型、上游状态/request id（以及请求上下文 request_id），不记录原始响应体、Authorization 或密钥。Provider 查询在数据库事务外执行，错误不会修改本地数据。
- 上传大小、导入行数、分页大小、会话有效期均有限制。
- `PARTSTOW_TRUSTED_PROXIES` 显式配置时才信任转发头，避免任意客户端伪造客户端 IP/协议。
- 生产由反向代理终止 TLS；`PARTSTOW_BASE_URL` 使用 HTTPS 时 Cookie 自动加 Secure。

## 7. 尚未执行的验证与已知限制

- 未进行独立安全审计或渗透测试；本地已执行 Python 运行时依赖审计（`pip-audit`：无已知漏洞）与前端生产依赖审计（`npm audit --omit=dev`：无已知漏洞）。前端 devDependencies（Vitest/tinypool 等测试工具链）审计存在 8 个已知问题且当前锁定版本无可用上游修复；这些工具不进入运行镜像，发布前应关注上游版本并在升级后复验。镜像漏洞扫描由 CI 的 Trivy 步骤配置，当前环境 Docker 守护进程不可用而未在本机执行。
- 已执行 Ruff 安全规则静态扫描（`ruff check backend/app --select S --ignore S101,S105,S110,S603`，排除项为既有内部不变式断言、命名误报或固定路径/受控参数的 `subprocess` 调用）；本地结果通过，并已加入 CI `security` job。该扫描不等于独立安全审计。
- 真实 Authelia 4.39.28 的浏览器验证来自 V0.1.0 历史记录（测试 IdP 自动化仍在 V1.0.0 回归中）；本版本未重跑真实 Authelia，也未与 Docker/OpenResty/1Panel 等生产拓扑联调。
- 真实 DigiKey API 凭据尚未提供，外部 Provider 的认证、真实字段映射、配额和数据使用条款尚未完成实网验收；当前 Provider 测试使用受控 HTTP 契约传输，不得据此标记 API-02 通过。
- 登录节流为单进程内存实现；多 worker 需要共享限流。
- 外部 Provider 的响应缓存、快照、本机限流和 OAuth Token 缓存均为单进程内存实现；多 worker 需改为共享存储并重新评估供应商条款。快照/缓存不持久化原始载荷，但内存中会短期保存候选数据。
- 全局 CSP 允许内联样式（Naive UI 需要）与 HTTPS 图片链接；已通过浏览器 E2E 验证 SPA 登录/工作流/新页面可运行，但未做独立 CSP 审计。Swagger UI 使用 CDN 资源的独立策略。
- 本地管理员恢复命令依赖文件系统与进程权限，不能替代对主机和 `/data` 的访问控制。
- 数据库备份不包含应用密钥、OIDC client secret 等配置；这些 Secret 必须单独备份。
- 多租户/项目级数据隔离不在当前范围；系统是单实例共享库，后端 RBAC 是授权边界。

## 8. 安全发布门禁

- 未登录、权限不足和未授权附件下载均被拒绝。
- 未映射 OIDC 用户不获得业务权限；本地管理员仍可在 IdP 中断时登录。
- OIDC state、nonce、签名、issuer、audience、过期时间、PKCE 及失败路径测试通过（测试 IdP 矩阵）；真实 Authelia 4.39.28 浏览器验证登录、退出、group 映射、未映射/禁用拒绝与 IdP 不可达时的本地管理员回退。
- 路径穿越、危险文件上传、CSRF、越权修改、敏感日志、登录节流、并发库存与幂等有自动化测试。
- BOM 发布锁定、采购需求合并只抵扣一次共享库存/在途、入库并发不超收、收货幂等、失败整体回滚、项目领用关联和采购收货流水的通用冲销保护均有自动化测试。
- 附件预览按实际字节检测、预览权限及响应头、伪装类型/主动内容拒绝、外链不抓取均有自动化测试。
- API Token 创建/一次性显示/撤销/过期/Scope/RBAC 联动/用户禁用/附件和管理接口越权、Provider 错误脱敏/超时/429/5xx/本地业务降级、请求体超限、XLSX 不安全归档、安全响应头和 OpenAPI 契约均有自动化测试。
- 不在代码、镜像及提交记录中保存真实凭据；依赖与镜像漏洞扫描需在具备 Docker/网络工具的 CI 环境执行并记录；真实供应商 API 需在获得维护者授权凭据后验收。
- 生产反向代理正确传递 HTTPS 与可信主机信息，`PARTSTOW_TRUSTED_PROXIES` 与实际代理匹配，生产环境关闭调试。

实现验证记录与未执行项见 [development.md](development.md)、[deployment.md](deployment.md) 和 [backup.md](backup.md)。
