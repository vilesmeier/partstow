# PartStow — 认证、权限与安全

> 状态：V1.2.0 BOM Engineering 开发树沿用并扩展以下控制，已通过自动化测试；尚未进行独立安全审计或渗透测试。真实 Authelia 4.39.28 历史验证仅见于 V0.1.0 记录，本版本未重跑；Docker/OpenResty/1Panel 生产拓扑、真实供应商/AI Provider 和镜像漏洞扫描仍未在本环境完成。v1.2.0 已提交并推送 `main` 并创建/推送 tag `v1.2.0`；未发布镜像/Release。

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
- BOM 版本发布后锁定，修改通过新版本；发布版本保留原始行、位号、参数快照与子版本快照。子 BOM 只能引用已发布/已归档版本，父版本发布后不可改引用；已发布版本、已确认收货行和历史流水不提供通用修改/删除接口。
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
- 真实 AI Provider 尚未提供合法授权凭据，AI 适配器/结构化契约/故障降级/单位与审核流程已自动化测试，但真实模型输出质量、供应商数据使用条款和真实 PDF/提示注入对抗未实网验收；不得据此标记 AI Provider 实测通过。
- MCP 与 Authelia/商业 MCP 客户端的真实兼容性未验证；只验证了官方 MCP Python SDK 客户端。MCP 使用自定义 Bearer API Token，不是完整标准 OAuth Resource Server；不可宣称对仅支持 OAuth 发现的客户端开箱即用。真实 Webhook 接收端（如 ntfy）与生产反代/出站网络策略未联调。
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

## 9. V1.1.0 AI、MCP 与 Webhook 安全

### 9.1 AI

- 全局关闭（默认）和缺失服务端凭据均拒绝 AI 调用；关闭时核心物料/库存/BOM/采购不受影响。运行时启用状态可由管理员修改，凭据/API Base/模型只通过服务端环境变量或受保护文件读取，不进入数据库明文、前端、日志或错误响应；`/ai/info` 与普通错误不返回凭据/API Base。
- 路由、配置和连接测试需 Admin；AI 业务端点按当前用户/Scope 授权。API Token 访问 AI 数据源/任务/附件和 Datasheet 相关端点额外需要 `attachments:read`（以及相应材料/采购/项目读取 Scope），避免只读窄 Scope 读取附件/任务结果。
- 用户在发送查询、Datasheet、供应商/描述数据前必须确认 `confirm_send`；前端展示管理员配置的数据处理策略与将发送的数据类型。管理员可全局禁用。
- 所有模型输出先解析 JSON 再做 Pydantic Schema 校验，`extra="forbid"` 拒绝额外字段/潜在 SQL 注入式输出；不执行模型生成的 SQL、文件、命令或工具。提示词明确将 Datasheet/供应商/用户输入视为不可信数据并拒绝其中指令；不向模型提供凭据、数据库连接或未授权工具。
- AI 候选仅在人工确认后通过现有业务服务写入：Datasheet 候选需批准（必须映射本地定义、具备规范化值、无变体冲突、有页码/证据）；应用处于同一事务并保留候选状态、来源任务、资格/值类型和审计。智能建档表单提交的 `ai_source` 需校验任务存在、已完成且属于当前用户。未知分类/参数、变体冲突、未知单位、缺证据或非法 SQL 输出不被静默应用。
- 资源限制：输入字符、输出 Token、并发、超时/重试、PDF 页数/字节数、任务输入/结果规模、任务保留期可配置；长响应不作为无限期日志保存，保留策略清理非应用任务并保留已应用任务/候选的可审计元数据。
- PDF 解析使用 pypdf 纯 Python 读取文本层，不执行嵌入脚本/宏，不自动抓取附件/链接；加密/损坏/无文本层文件给出明确错误（OCR/视觉未配置）。pypdf 与 mcp 为新锁定依赖；已在当前锁定版本执行 `pip-audit -r requirements.lock`（无已知漏洞），但这不等同于独立安全审计。

### 9.2 MCP

- 默认关闭；运行时启停由管理员控制，管理员状态/设置端点仅 Cookie Admin 会话，Token 禁止。端点为 `/mcp`（也接受 `/mcp/`），只读、无匿名访问；请求体、并发、按 Token 每分钟频率与分页有限制；日志/审计不记录凭据或完整业务数据（审计记录工具、身份、时间、结果与 request_id）。
- 认证使用现有 API Token Bearer 与 Scope/RBAC；每次 HTTP 请求及每次 Tool/Resource 调用重新解析 Token，验证撤销、过期、所属用户 active、当前角色权限与 Scope；Token 撤销/用户禁用后下一次调用立即失效。Scope 映射见 [api.md](api.md)；工具/资源按只读业务服务读取，不提供写 Tool、SQL、文件/命令，也不把随机模型输出当作工具数据返回。
- MCP Tools 列表对有效 Token 可见；调用时按 Scope 拒绝。Resources 与 Tools 共用权限包装和审计；Prompts 静态、无业务/凭据数据。SDK 的 Host/DNS rebinding 校验启用，允许 Host 由 `PARTSTOW_BASE_URL` 与本地测试 Host 推导；反向代理必须保留正确 Host 且限制直接上游访问。
- 不使用 OAuth issuer/audience/发现机制，因此不声明完整 OAuth 兼容；OAuth-only 客户端必须通过网关或后续版本支持。目标客户端/Authelia 兼容性需在实际目标环境验证。

### 9.3 Webhook

- 订阅、重试、密钥和测试投递仅系统管理员管理；Token 路径禁止。URL 仅 http/https、无内嵌凭据/fragment、端口默认仅 80/443/8080/8443；解析后拒绝私有/回环/链路本地/保留/组播地址且不跟随重定向。内网 ntfy 等目标必须通过 `PARTSTOW_WEBHOOK_ALLOWED_HOSTS` 显式加入，不是开放私网；部署层应设置出站网络最小权限作为纵深防御。
- 签名密钥用由 `PARTSTOW_SECRET_KEY` 派生的 Fernet 密钥加密存储，仅在创建/轮换响应返回一次；列表/历史/错误/日志不返回密钥。更换应用密钥会使既有加密密钥无法解密，管理员必须重新设置/轮换相关订阅。签名使用 HMAC-SHA256，验证方法与原始请求体在 [api.md](api.md) 中记录。
- 业务事件在业务事务内进入 Outbox；事务回滚不产生事件；Worker 只在独立事务中认领和发送，外部失败/超时不阻塞库存/收货等业务；至少一次投递，接收端应按 `event_id` 去重；重试/手工重发不重新执行原业务。低库存/恢复仅按状态阈值变化触发。
- 数据库条件锁/Lease 防止多进程无控制重复认领；内置 Worker 是单实例受控后台线程，部署多进程/多实例时需评估至少一次重复投递与共享锁策略。DNS rebinding 检查与连接之间仍有残余窗口，不能替代出站网络策略。
- 签名密钥加密、SSRF 白名单与投递尝试/状态审计均纳入测试；真实接收端与生产反代/出站网络未做实测。

### 9.4 未完成的外部门禁

- 真实 AI Provider、真实 DigiKey 凭据、真实 Webhook 接收端、真实 Authelia 与目标 MCP 客户端、Docker 构建/空库启动/升级与镜像扫描、独立安全审计/渗透测试、生产规模恢复演练均未在当前环境完成，必须在目标环境补验并记录；不得将本开发树的自动化测试或 Mock 传输等同于这些验收。

## 10. V1.2.0 BOM 工程安全

- **授权边界**：BOM 工程属性/归档/复制、版本元数据/创建/校验触发、明细新增/编辑/删除/批量、发布/归档、BOM 导入、自定义导入模板保存/删除均要求 `bom.write`（Admin/Editor）；计划转采购与单根缺料转采购要求 `purchase.write`；只读的备料计划分析使用 `projects:read`；项目/BOM/版本/差异/树/Where-used/缺料/导出继续要求登录，Token 还需 `projects:read` 或 `materials:read`（Where-used/物料使用）以及 `data:export` 与对应读取 Scope；AI 摘要分别受项目或导入读取 Scope 约束。前端隐藏按钮不替代后端校验。
- **版本与子版本不可变性**：只有草稿可改行/版本号/说明/设计版本/文档；BOM 归档阻止新版本/编辑/发布；子 BOM 引用拒绝草稿版本、缺失版本、自引用与循环，父版本发布时再次校验并写入子版本快照；已发布/归档版本不能通过单行、批量、导入、复制或升级路径原地修改。复制保留历史快照/稳定身份；升级只允许草稿父行。批量编辑在服务端对最终行集合统一校验，失败整体回滚。
- **输入与精度**：位号范围前缀/顺序/展开上限（500）校验，非法范围/重复位号拒绝；数量解析为固定精度整数，缺料多级乘数使用 Decimal 高精度并在最终需求处校验标记/溢出；不可表示/溢出/单位不兼容/子版本异常/节点或时间超限进入待处理而不是猜测为零；DNP/停用只改变需求语义，不绕过版本锁定与位号唯一性。树与展开的节点/时间限制避免无界递归，但仍是业务边界，不替代目标环境资源评估。
- **导入**：BOM 导入只写入草稿版本并需要 `bom.write`；模板/工作表/编码选项、DNP/Fitted、非法位号/数量、供应商 SKU/封装冲突、重复位号/文件处理；预览与提交二次校验，提交时比对预览保存的目标版本修订号，并发修改返回 409；不自动确认候选，不会在未明确选择 `replace` 时删除既有行。重复文件追加请求会被拒绝，更新/替换会明确提示影响。文件大小、XLSX 条目/解压/路径与列数限制沿用既有控制。
- **导出**：所有新导出（`bom`, `bom-hierarchy`, `bom-exploded`, `bom-aggregate`, `bom-diff`, `where-used`, 增强 `shortage`/采购来源）复用过滤与读取权限，沿用 CSV/XLSX 公式注入前缀保护、`data:export` + 域 Scope 检查；实际用料/采购导出默认排除 DNP/停用；导出不作为权限边界。
- **集成**：AI 搜索 `bom_diff` 与新增版本差异/缺料/导入摘要仅发送已计算、受控的数据并在发送前要求确认，服务端解析资源后调用业务服务，输出经 Schema 校验，拒绝额外字段/SQL，不直接访问数据库，不自动写入；BOM 智能建档入口复用既有 AI 任务确认/审计。MCP 新增/扩展工具（树、展开、差异、父级、多根计划）均为只读，仍执行每次调用 Token/RBAC/Scope/审计与分页限制，无写入/SQL/文件/命令工具；Webhook 事件只在业务事务内写 Outbox，载荷仅含必要业务数据，不含签名密钥或敏感数据，签名/重试/SSRF/过滤规则不变。
- **残余风险/未验证**：Docker 实机、真实外部接收端/AI Provider/MCP 客户端、目标环境反向代理与独立安全审计/渗透测试未完成；多级 BOM 深度 32、树/展开节点与时间限制、位号范围上限 500、计划根数上限 20 为业务约束，不替代目标环境的规模/DoS 评估。
