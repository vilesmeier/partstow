# PartStow — REST API

> 状态：V1.2.0 BOM Engineering 开发树已实现（版本号 1.2.0，基于 v1.1.0；BOM-01～BOM-14、UI-10、QA-05），已提交并推送 `main` 并创建/推送 tag `v1.2.0`，未发布镜像/Release；运行时 OpenAPI 位于 `GET /api/openapi.json`，Swagger UI 位于 `GET /api/docs`。本文记录当前开发树已交付资源；真实供应商/AI Provider 凭据、Docker 实机、真实 Authelia/MCP 客户端与独立安全审计待目标环境确认。库存预留、通知、多语言等 P3 接口不在本版本中。

## 1. 通用约定

- 所有接口以 `/api/v1` 为前缀，除 `/health/*`、`/meta`、认证入口和 `/auth/oidc/callback` 外均要求认证。
- 支持两种认证：浏览器会话 Cookie（`partstow_session`）和 API Token（`Authorization: Bearer <token>`）。使用 Cookie 的 `POST`/`PATCH`/`PUT`/`DELETE` 请求必须携带 `X-CSRF-Token`；Bearer Token 请求不需要 CSRF，但始终必须满足 Token Scope 与所属用户当前 RBAC 权限。Token 不得放在 URL 查询参数中。
- 会话 Cookie：`partstow_session`，HTTP-only，默认 `SameSite=Lax`；当 `PARTSTOW_BASE_URL` 为 HTTPS 时带 `Secure`。
- 本地登录或 `/auth/oidc/callback` 成功后浏览器获得会话；`GET /auth/me` 返回当前用户、权限和 CSRF token。
- 所有 `POST`、`PATCH`、`PUT`、`DELETE` 请求必须带 `X-CSRF-Token` 头（本地登录和 OIDC 入口/回调除外）；值来自登录响应或 `/auth/me`。缺失/错误返回 `403 csrf_failed`。
- 统一错误体：

```json
{
  "code": "insufficient_stock",
  "message": "Not enough stock at this lot and location",
  "details": {"available": "2", "requested": "7"},
  "request_id": "…"
}
```

- 所有响应带 `X-Request-ID`；应用日志与错误体使用同一个 request id。
- 列表使用 `page`（从 1 开始）与 `page_size`（1–100），返回 `items`、`total`、`page`、`page_size`、`pages`。排序通过 `sort=field` 或 `sort=-field` 控制，字段受限；无效字段返回 422。
- 时间使用 UTC ISO 8601；API 返回的时间带 UTC 标识。数据库不存储本地时间。
- 数量/数值参数使用十进制字符串，单位单独返回；例如 `"quantity": "1.250"`、`"base_unit": "m"`。不接收二进制浮点形式。
- 物料编辑必须提交当前 `revision`；库存写入与采购收货支持 `Idempotency-Key` 头。同键同请求重放原结果，同键不同请求返回 `409 idempotency_conflict`。幂等记录与业务事务同提交。
- 状态冲突、版本冲突、重复唯一键等返回 `409`；输入校验失败返回 `422`；未登录/无效 Token `401`；无权限/Scope 不足/CSRF 失败 `403`；不存在 `404`；上传/请求体过大 `413`；登录失败过多次或 Provider 限流 `429`。
- Token 相关错误码：`invalid_token`（401，令牌不存在/过期/撤销/所属用户禁用）、`token_scope_not_allowed`（403，令牌不允许访问该接口）、`insufficient_scope`（403，令牌缺少所需 Scope）。
- 权限：所有读取接口（包括搜索、缺料分析、合并预览、导出和附件下载/预览）要求已登录。项目/BOM 写接口与 BOM 导入需要 `bom.write`；采购需求/订单/收货写接口及缺料转采购需求需要 `purchase.write`；库存写入、项目领用仍需要 `inventory.write`。Admin/Editor 拥有 `bom.write` 与 `purchase.write`；Operator/Viewer 对 BOM/采购只读。
- 采购不保存价格、金额、币种或成本字段。所有数量使用十进制字符串，单位另行返回，禁止二进制浮点。

## 2. 健康与元信息

| 方法/路径 | 说明 |
|---|---|
| `GET /health/live` | 进程存活，不访问数据库 |
| `GET /health/ready` | 检查数据库连接与数据目录可写；不就绪返回 503 |
| `GET /meta` | 应用版本、时区、OIDC 是否启用、角色、单位族、导入/上传限制、可用 API Scope；不需要登录 |

## 3. 认证、账户与安全

| 方法/路径 | 说明 |
|---|---|
| `POST /auth/local/login` | JSON `{username,password}`，设置会话 Cookie，返回 `{user,csrf_token,auth_method,expires_at}` |
| `GET /auth/oidc/start` | 302 到配置的 IdP，设置短期 OIDC state Cookie；OIDC 关闭时 404 |
| `GET /auth/oidc/callback` | 校验 state/PKCE/ID Token，成功后设置会话并 302 到 `/`；失败 302 到 `/login?oidc_error=<code>` |
| `GET /auth/me` | 当前用户、权限、CSRF token、认证方式 |
| `POST /auth/logout` | 删除当前会话，返回 `{"logout_url": ...}`；OIDC 登录可能返回 IdP 结束会话 URL |
| `POST /auth/password` | 当前用户修改本地密码；保留当前会话、撤销其他会话 |
| `GET /users`、`POST /users`、`PATCH /users/{id}` | Admin 管理本地/OIDC 用户；创建本地用户需密码与角色；不会删除历史账号 |
| `GET /audit-logs` | Admin 查询审计日志，支持 `action/actor_id/target_type/target_id/result/date_from/date_to` 过滤 |
| `GET /api-tokens` | 列出当前用户的 Token 元数据（不含原始令牌/摘要）；Admin 可用 `?all=true` 或 `user_id=` 查看其他用户；仅 Cookie 会话可调用 |
| `POST /api-tokens` | 创建 Token：`{name, scopes, expires_in_days?, user_id?}`；需当前用户权限可授予这些 Scope；响应只此一次返回 `token`；写审计 `api_token.create` |
| `POST /api-tokens/{id}/revoke` | 撤销 Token，立即失效；幂等；写审计 `api_token.revoke` |

角色为 `Admin`、`Editor`、`Operator`、`Viewer`；OIDC 角色由 `oidc_group_role_mappings` 决定。OIDC 用户角色不允许通过用户接口绕过 group 映射改写。禁用账号不能登录或继续使用会话。

OIDC 错误码包括 `oidc_state_invalid`、`oidc_state_expired`、`oidc_nonce_invalid`、`oidc_invalid_token`、`oidc_unmapped_user`、`oidc_user_disabled`、`oidc_discovery_failed` 等；具体名称以实现为准，错误细节不包含 token。

## 4. 分类与参数模板

| 方法/路径 | 说明 |
|---|---|
| `GET /categories` | 全部分类（含停用）的扁平有序列表，含路径、子节点数和物料引用数 |
| `GET /categories/{id}` | 单个分类 |
| `POST /categories` | 创建分类；`code` 规范化为大写，全局唯一；同层名称不重复 |
| `PATCH /categories/{id}` | 改码/名称/父子关系/排序/状态；禁止循环、禁在有活动子节点或活动物料时停用 |
| `GET /categories/{id}/parameters` | 返回该分类的有效参数模板（包含祖先继承和覆盖） |
| `POST /categories/{id}/parameters` | 新增本分类模板；与祖先同 `key` 时为兼容覆盖 |
| `PATCH /categories/{id}/parameters/{definition_id}` | 仅修改本分类定义的 label/required/描述/排序/数值范围/枚举选项；类型、单位族、基础单位、scale 不可原地修改 |
| `DELETE /categories/{id}/parameters/{definition_id}` | 仅删除无参数值引用、且无后代覆盖的定义 |

参数类型：`text`、`number`、`boolean`、`enum`。数值参数必须有 `scale`；可选 `unit_family`/`base_unit`，单位为同一 unit family 内的单位；`min_value`/`max_value` 在基础单位下用十进制字符串表达。枚举选项子分类必须为父级选项子集；数值覆盖必须保持相同单位族/基础单位/scale，且范围落在父级范围内。修改已有值范围或删除选项时会检查现有参数值。

`PATCH /settings` 由 Admin 修改 `timezone` 与 `oidc_group_role_mappings`。`GET /settings` 返回版本、数据库类型、schema revision、健康状态、当前设置与非敏感配置摘要。

## 5. 物料、制造商与供应商

| 方法/路径 | 说明 |
|---|---|
| `GET /manufacturers`、`POST /manufacturers`、`GET/PATCH /manufacturers/{id}` | 制造商列表、创建、查看、状态/名称/网站修改；名称按 NFKC+大小写+空白规范化查重 |
| `GET/POST/PATCH /suppliers`、`GET /suppliers/{id}` | 同上，供应链独立维护 |
| `GET /tags` | 已使用标签列表 |
| `GET /parts` | 物料列表/搜索；筛选：`q`、分类（含后代）、制造商、标签、封装、状态、库位（含后代）、库存状态、参数范围；摘要含 `available_stock`、`physical_stock` 与 `in_transit` |
| `GET /parts/duplicate-candidates?manufacturer_id=&mpn=` | 返回同制造商+规范化 MPN 的候选物料，不自动合并 |
| `GET /parts/{id}` | 详情：参数定义当前值、供应商渠道、重复候选、库存与在途汇总、`project_references`（最近 50 项，含项目/BOM/版本/位号/数量）与 `purchase_history`（最近 20 条订单行，含供应商/渠道/状态/已收/取消/待收）；不返回附件二进制 |
| `POST /parts` | 创建；`internal_code` 省略时自动分配 `P-000001` 形式编号；必填参数必需；分类/制造商必须启用 |
| `PATCH /parts/{id}` | 提交 `revision`；支持字段修改、标签/参数替换；改变分类时必须同时提交完整 `parameters`；有库存历史或采购需求/订单引用后不能修改基础单位或精度 |
| `POST /parts/{id}/archive`、`POST /parts/{id}/unarchive` | 需要 `{revision}`；归档后只读；恢复为停用状态 |
| `DELETE /parts/{id}` | 仅当无库存批次、供应商渠道、附件、BOM 行、采购需求/订单行或替代关系引用时可硬删除，否则 409 |
| `POST /parts/{id}/supplier-parts` | 关联供应商 SKU/链接/观察时间；同供应商 SKU 查重 |
| `GET/PATCH/DELETE /parts/{id}/supplier-parts/{sid}` | 查看/修改/删除渠道；删除渠道不删除物料；被采购订单行引用的渠道不能删除 |
| `GET /parts/{id}/alternatives` | 列出定向替代关系（目标物料、备注） |
| `POST /parts/{id}/alternatives` | 建立替代关系：`{alternative_part_id, note?}`；禁止自关联和重复元组；不改变库存 |
| `PATCH/DELETE /parts/{id}/alternatives/{alternative_id}` | 修改备注或删除替代关系 |
| `POST /parts/bulk-edit/preview` | 传入 `{items:[{part_id,revision}],changes}`，返回逐项 before/after、错误和可应用数量 |
| `POST /parts/bulk-edit` | 重新校验后提交；任何项无效时整体拒绝，全部在事务内条件更新 |

`changes` 仅允许 `category_id`、`manufacturer_id`、`package`、`status`。批量改分类时，若物料已有参数值或目标分类有必填参数，预览会报错并拒绝，需逐项编辑。

`parameters` 输入形式：`[{definition_id, value, unit?}]`。数值 value 必须是十进制字符串，`unit` 为该定义单位族内的单位；不传 unit 时按定义基础单位解释。文本/枚举为字符串，布尔为 JSON boolean。当前分类有效定义中所有 `required=true` 的参数都必须出现。

## 6. 库位、批次、库存与流水

| 方法/路径 | 说明 |
|---|---|
| `GET /locations`、`GET /locations/{id}` | 库位扁平有序列表/详情，含路径、库存存在性、可用性 |
| `POST /locations`、`PATCH /locations/{id}` | 创建/修改库位；编码大写唯一；禁止循环；有库存时不能停用或切换 normal/quarantine；有活动子库位时不能停用 |
| `GET /lots`、`GET /lots/{id}` | 批次查询，支持物料、状态、关键词、分页/排序 |
| `POST /lots/{id}/archive` | 仅当该批次所有库位结存为 0 时可归档；归档后不能继续入库，历史仍可查 |
| `GET /stock`、`GET /stock/{id}` | 结存查询；支持物料、库位（含后代）、批次、可用性、是否含零、关键词 |
| `GET /movements`、`GET /movements/{id}` | 流水查询；支持物料、批次、库位、操作者、类型、group、项目、BOM 版本、时间范围、分页/排序；响应含项目/版本关联与 `receipt_item_id` |
| `POST /inventory/receive` | 手工入库；可复用/新建批次，创建/增加结存，写 `receive` 流水 |
| `POST /inventory/issue` | 指定结存出库；可选 `project_id`、`bom_version_id`；原子条件扣减，库存不足 409；项目须存在且未归档，BOM 版本必须属于该项目 |
| `POST /inventory/transfer` | 同批次从源库位移到目标库位；同事务生成 `transfer_out` 和 `transfer_in`，group_id 关联；总量不变 |
| `POST /inventory/adjust` | 盘点/调整；提交 `stock_item_id`、`counted_quantity` 和当前 `expected_revision`；版本变化返回 409 并给出当前数量/revision |
| `POST /inventory/reverse` | 冲销一组流水；引用原流水、拒绝重复冲销或冲销冲销；任一反向库存不足则事务回滚；反向流水复制项目/BOM 关联，采购收货流水不能通过通用冲销处理 |

`POST /inventory/*` 都接受可选 `Idempotency-Key` 头；前端应始终生成并在同一次提交重试时复用。库存操作响应包含更新后的结存对象、流水（移库两条）以及各自 revision。`quarantine` 库位结存计入实物总量、不计入可用量。项目领用记录写在库存流水的 `project_id`/`bom_version_id` 上，`GET /movements?project_id=...` 可查项目流水；`GET /movements?part_id=...` 同时保留项目关联。

`GET /parts/{id}` 与列表中的 `available_stock` 仅汇总 `availability=normal` 的库位；`physical_stock` 汇总全部库位。`min_stock` 与可用量比较得出 `out_of_stock` / `low_stock` / `in_stock`。

## 7. 附件

| 方法/路径 | 说明 |
|---|---|
| `GET /parts/{id}/attachments` | 列出物料附件/外链；每项含计算字段 `previewable` |
| `POST /parts/{id}/attachments` | `multipart/form-data`：上传文件（`file`，可带 `title/doc_type/note`）或创建外链（`title` + `url` + 可选元数据），二选一 |
| `DELETE /parts/{id}/attachments/{attachment_id}` | 解除关联并在无其他引用时删除存储；文件删除在数据库提交后执行 |
| `GET /attachments/{attachment_id}/download` | 受登录保护的本地文件下载；外链无此下载，返回 404 |
| `GET /attachments/{attachment_id}/preview` | 仅对实际内容为 PNG/JPEG/GIF/WebP/BMP/PDF 的文件以内联方式返回；其他内容与外部链接返回 415/404，需登录 |

文件校验扩展名白名单与 `PARTSTOW_UPLOAD_MAX_SIZE`，随机存储键，保存 SHA-256、大小、MIME、上传者和时间。外链仅接受 http/https，不自动抓取。预览接口每次重新按实际字节检测安全 MIME，而不是信任扩展名或上传 MIME；图片和 PDF 使用 `Content-Disposition: inline`、`X-Content-Type-Options: nosniff`、受限 CSP 和私有缓存策略。HTML/SVG 等主动内容和其他文件只能下载；外部链接永不抓取或内联。

## 8. 导入与导出

### 导入

| 方法/路径 | 说明 |
|---|---|
| `POST /imports/preview` | `multipart/form-data`：`import_type`（`parts`/`opening_stock`/`bom`）、`file`、可选 `options` JSON。保存文件、生成预览并记录 ImportJob；只读业务数据 |
| `GET /imports`、`GET /imports/{id}` | 导入任务记录、策略、文件摘要、预览/提交结果 |
| `POST /imports/{id}/commit` | `{selected_rows?: [行号...]}`；重新校验后提交选中有效行；同一 job 重复提交返回原结果，不重复入库 |
| `GET /import-templates?import_type=bom` | 列出内置与已保存的 BOM 字段映射模板（`ImportTemplateView`） |
| `POST /import-templates` | 保存自定义模板 `{name,description?,field_mapping}`；需要 `bom.write` |
| `DELETE /import-templates/{id}` | 删除自定义模板；内置模板返回 422 `builtin_template_locked`；需要 `bom.write` |

`options` 字段：

```json
{
  "field_mapping": {"源列名": "目标字段", "Vds": "param:vds"},
  "mode": "create",
  "match_field": "internal_code",
  "update_fields": ["name", "package"],
  "bom_version_id": "可选，仅 bom 导入；目标必须是草稿版本",
  "bom_strategy": "append 或 update 或 replace，仅 bom 导入",
  "template_id": "可选，内置或自定义 BOM 映射模板",
  "sheet_name": "可选，XLSX 工作表名称",
  "encoding": "可选，CSV 编码：utf-8-sig、utf-8、gb18030"
}
```

- 支持 `.csv`（默认 `utf-8-sig`，可选 `utf-8`/`gb18030`）与 `.xlsx`（首个工作表；可用 `sheet_name` 选择，预览返回 `available_sheets`/`selected_sheet`）。
- BOM 导入预览返回 `template_id/template_name`、`matched_rows/unmatched_rows/conflict_rows/error_rows` 与 `bom_diff`（`strategy/creates/updates/deletes/unchanged/conflicts/errors/removed_items/unchanged_items`）。提交结果包含 `deleted_rows`。
- 未提供 `field_mapping` 时按中英文列名别名自动映射；物料创建模式还会把匹配某个参数 `key` 的列自动映射为 `param:<key>`。显式映射必须包含所需字段。
- `parts` 创建模式必需映射 `name`、`category_code`、`base_unit`；可选 `internal_code/manufacturer/mpn/package/description/quantity_scale/min_stock/tags/status`。
- `parts` 更新模式要求 `update_fields` 非空，支持 `name/manufacturer/mpn/package/description/min_stock/tags/status`；不支持在导入中修改分类、基础单位、quantity_scale 或动态参数。匹配字段由 `match_field` 决定：`internal_code` 或 `manufacturer_mpn`。
- `parts` 创建模式可用 `param:<key>` 目标字段导入该分类有效模板中的参数值。数值单元格可为 `650`（按基础单位）或 `0.65 kV`（同单位族换算）；布尔接受 `true/false/1/0/yes/no`；枚举须为配置选项之一；文本为字符串。必填参数未提供时该行会报 `required_parameters_missing`，未知参数 key 报 `unknown_parameter_for_category:<key>`，类型/范围/单位校验失败报 `invalid_parameter_value`。数值范围/单位/选项仍由服务端分类模板校验。
- 分类与制造商必须预先存在且启用；导入不会自动创建新分类或新制造商。标签可自动创建。
- 重复内部编号、文件中重复行、同制造商+MPN 候选均会在预览中报错/提示；创建模式不隐式合并。
- 期初库存必需映射 `internal_code`、`location_code`、`lot_code`、`quantity`；可选外部批号/来源/日期/备注。提交时通过 Inventory Service 生成真实入库流水，并在流水中记录 `import_job_id` 与行号；同一导入文件哈希不能重复提交。
- BOM 导入仅写入草稿版本（项目未归档），`bom_strategy` 默认 `append`：`append` 追加；`update` 按已存在明细的位号、内部编号或制造商+MPN 唯一定位并更新；`replace` 明确删除目标版本当前全部明细后重建。必需映射 `quantity`，并且至少映射 `internal_code/mpn/name/designators/supplier_sku` 中一个。支持 `template_id` 选择内置（Altium/KiCad/PartStow/通用）或自定义模板，也支持中英文列名自动映射。
- BOM 导入字段除既有字段外支持 `raw_description`、`supplier`、`supplier_sku`、`note`、`source`、`line_no`、`enabled`；`dnp`/`fitted` 规则不变。位号支持范围；非法/重复位号、非法数量、非法 `line_no`/`enabled` 使该行不可提交。
- BOM 匹配优先级为内部编号精确匹配 → 制造商+MPN 精确匹配 → 已确认供应商渠道的供应商 SKU（供应商+SKU；无供应商时仅唯一 SKU）；封装与候选物料不一致、型号/供应商 SKU 歧义、缺少制造商时不会自动绑定，分别产生 `package_mismatch`、`ambiguous_manufacturer_mpn`、`ambiguous_supplier_sku`、`manufacturer_required` 等告警并保留候选。候选不自动确认。
- 更新策略会保留未映射列对应字段，并在行数据中返回 `existing_item_id/changed_fields/changed`；同一现有明细被多行匹配或匹配歧义报 `ambiguous_existing_match`/`duplicate_import_match`。预览/提交均进行位号唯一性检查；提交前若目标草稿版本修订号已变化，返回 409 `bom_version_conflict`。BOM 追加策略重复提交相同文件哈希到相同版本会被拒绝；`update`/`replace` 在预览中提示重复文件影响但不重复新增明细。
- BOM 导入会记录 job 类型 `bom` 及策略/模板/工作表/编码；提交结果与审计保留行引用、删除行数和新版本修订。
- 导入在进程内同步执行；无 Redis/消息队列。文件保存在数据目录的 `imports/temporary/`。

### 导出

| 方法/路径 | 说明 |
|---|---|
| `GET /exports/parts` | 物料导出；过滤参数与 `/parts` 一致（`q/category_id/manufacturer_id/tag/package/status/location_id/stock_status/parameter_filters`） |
| `GET /exports/stock` | 结存导出；过滤参数与 `/stock` 一致 |
| `GET /exports/movements` | 流水导出；过滤参数与 `/movements` 一致（`type` 为筛选别名） |
| `GET /exports/bom` | BOM 版本导出；必须提供 `bom_version_id`；保留版本、原始位号、原始字段、命中物料、数量/单位/精度和参数快照 JSON |
| `GET /exports/bom-hierarchy` | 层级 BOM 导出；必须提供 `bom_version_id`；输出全部层级、固定子版本、父子路径、每层数量、DNP/停用/子 BOM 与原始字段 |
| `GET /exports/bom-exploded` | 有效叶子展开导出；必须提供 `bom_version_id` 与 `planned_quantity`；输出每个有效叶子来源路径、累计需求/部分需求、待处理行、库存/缺口；不包含 DNP/停用排除行 |
| `GET /exports/bom-aggregate` | 聚合物料导出；必须提供 `bom_version_id` 与 `planned_quantity`；按物料聚合总需求与库存/在途/缺口，并包含待处理行（不视为零），不包含 DNP/停用排除行 |
| `GET /exports/bom-diff` | 版本差异导出；必须提供 `bom_version_id`、`other_version_id` 与 `planned_quantity`；输出行级新增/删除/变更、需求影响、父级引用与采购申请摘要 |
| `GET /exports/shortage` | 缺料结果导出；必须提供 `bom_version_id` 与 `planned_quantity`；包含 part 行、pending 行与 excluded（DNP/停用）行、两口径缺料、来源/批次/齐套信息、多级标志与库存位置口径 |
| `GET /exports/where-used` | Where-used 导出；必须提供 `part_id`，支持 `project_id/bom_id/state/bom_type/version_scope/reference_scope/include_subassemblies`；含根位置、叶行、当前/历史版本、DNP/停用、层级、每台根用量与路径 |
| `GET /exports/purchase-requests` | 采购需求导出；支持 `q/state/source_type/project_id/bom_version_id/part_id` 过滤；含来源 JSON 与分配数量 |
| `GET /exports/purchase-orders` | 采购订单行导出；支持 `q/state/supplier_id/part_id/ordered_from/ordered_to`；含状态、已收/取消/待收数量、来源分配 JSON、供应商渠道与订单时间 |
| 通用查询参数 | `format=csv`（默认）或 `format=xlsx` |

导出保留基础单位、标度、参数值与单位；物料导出含动态参数 JSON 列。CSV 使用 UTF-8 BOM，XLSX 使用标准工作簿。所有 CSV/XLSX 字符串单元格在写入前进行公式注入前缀保护（`=`, `+`, `-`, `@` 开头的字符串加单引号前缀）。导出不等同于数据库+附件的完整备份；完整备份请使用 `partstow backup`。导出按当前账号读取权限提供，不接受把导出当作授权边界的假设。

## 9. 搜索与仪表盘

| 方法/路径 | 说明 |
|---|---|
| `GET /search?q=&limit=` | 物料内部编号/名称/MPN/标签检索，分页返回物料摘要 |
| `GET /dashboard` | 活跃物料/分类/库位/项目数量；按单位分组的库存与在途；低库存、缺货、最近流水；待处理 BOM 行数（未匹配或单位/精度问题）、待确认采购需求数、已下单/部分收货订单数量与最近订单；不混加不同单位 |

仪表盘中的 `in_transit_by_unit` 只统计 `ordered`/`partially_received` 订单的 `ordered - cancelled - received`，草稿、取消、已关闭和已收货订单为 0；`pending_bom_item_count` 只统计未归档项目中草稿/已发布版本里物料未匹配、单位不可换算、精度丢失或溢出的行。待收订单摘要不含价格。

## 10. 项目与 BOM

项目接口：

| 方法/路径 | 说明 |
|---|---|
| `GET /projects` | 分页列表；支持 `q/status/owner_id/sort`；`ProjectView` 含 `bom_count` 与三个 URL |
| `POST /projects` | `{code,name,description?,owner_id?,external_url?,code_url?,eda_url?}`；项目编号规范化为大写且全局唯一；负责人必须是启用用户；201 返回详情 |
| `GET /projects/{id}` | 项目详情及 `boms`（每个 BOM 含版本摘要与行数） |
| `PATCH /projects/{id}` | 修改项目档案；归档项目只读；只允许活跃用户作为负责人 |
| `GET /projects/owner-options` | 当前启用用户的最小选项 `{id,username,display_name}`；需要 `bom.write` |
| `POST /projects/{id}/archive`、`POST /projects/{id}/unarchive` | 归档/恢复项目；归档保留历史并冻结 BOM 编辑；重复状态返回 409 |
| `GET /projects/{id}/boms`、`POST /projects/{id}/boms` | 项目 BOM 列表/创建；BOM 编号同项目唯一 |

BOM 接口：

| 方法/路径 | 说明 |
|---|---|
| `GET /boms` | 全局 BOM 分页列表；支持 `q/project_id/bom_type/status/sort`；返回工程属性、当前版本与依赖计数 |
| `GET /boms/{id}`、`PATCH /boms/{id}` | BOM 工程属性、状态与版本摘要；可修改类型/描述/设计/PCB 版本/链接/维护人；项目或 BOM 归档时拒绝写操作 |
| `POST /boms/{id}/archive`、`POST /boms/{id}/unarchive` | BOM 归档/恢复；归档不改变已发布版本内容，但阻止新建版本/编辑/发布 |
| `POST /boms/{id}/copy` | 复制到启用项目，生成独立 BOM 与草稿版本；`{project_id,code,name,version,source_version_id?,note?,description?,bom_type?,...}`；保留快照/稳定身份 |
| `POST /boms/{id}/versions` | `{version,copy_from_version_id?,note?,previous_version_id?,design_revision?,doc_url?}`；创建草稿，可复制同 BOM 已有版本明细（保留快照/稳定身份）；版本号同 BOM 唯一 |
| `GET /bom-versions/options` | 已发布/已归档子版本选项；支持 `q`、`limit`（1–100）、`exclude_version_id`；返回项目/BOM/版本/状态 |
| `GET /bom-versions/{id}` | 版本详情：前序版本/设计版本/文档/修订号、状态、说明、发布/归档人、全部行（DNP/启用/来源/原始字段、稳定身份、位号展开列表、子版本引用与快照）、候选与发布快照 |
| `PATCH /bom-versions/{id}` | 仅草稿可改版本号/说明/设计版本/文档；支持 `expected_revision`；发布/归档版本返回 409 `bom_version_locked` |
| `GET /bom-versions/{id}/validation` | 发布前校验：项目/BOM 状态、空版本、位号、物料/子 BOM 互斥与子版本约束；返回 errors/warnings 与 checked_at |
| `GET /bom-versions/{id}/tree?planned_quantity=N` | 多级 BOM 树：固定子版本、每根乘数/用量、单位问题、深度/节点限制与问题清单 |
| `GET /bom-versions/{id}/subassembly-upgrades` | 子 BOM 行升级候选（较新的已发布版本）与差异摘要；不自动修改父 BOM |
| `POST /bom-versions/{id}/items`、`PATCH/DELETE /bom-versions/{id}/items/{item_id}` | 仅草稿且项目/BOM 活跃；字段含 `part_id/child_bom_version_id/designators/quantity/quantity_scale/unit/raw_*`（含描述/供应商/料号）、`note/source/line_no/sort_order/dnp/enabled/expected_revision`；数量精确到 scale 且 >0 |
| `POST /bom-versions/{id}/items/batch` | 单事务批量编辑 `{creates?,updates?,deletes?,expected_revision?}`；按最终状态校验位号唯一/数量/互斥/子版本/并发；返回计数与版本详情 |
| `POST /bom-versions/{id}/release` | 发布草稿并冻结；先校验，再写入匹配物料身份/参数与子版本快照；失败不产生部分锁定 |
| `POST /bom-versions/{id}/archive` | 归档草稿或已发布版本；已归档版本只读，重复归档 409 |
| `GET /bom-versions/{id}/diff?other_version_id=&planned_quantity=` | 版本差异（允许跨 BOM）；返回 base/other BOM 信息、added/removed/changed/unchanged、变更字段、需求与缺料影响、父级引用/采购申请；`planned_quantity` 默认 1 |
| `GET /bom-versions/{id}/shortage?planned_quantity=N` | 缺料分析；多根展开入口为备料分析；返回两口径、库存位置/批次、来源路径/根乘数、pending 与 excluded（DNP/停用）、齐套标记；不预留库存 |
| `POST /bom-versions/{id}/purchase-requests` | 单根缺料生成采购需求；`purchase.write`；body `{planned_quantity,basis,items?,notes?}`；按来源/版本/计划/part 去重 |
| `GET /boms/{id}/where-used` | 子 BOM 父级引用；支持 `version_id/project_id/state/bom_type/include_indirect/outdated_only`；含最新/引用版本、旧版标记与路径 |

Where-used 接口：

| 方法/路径 | 说明 |
|---|---|
| `GET /parts/{part_id}/where-used` | 分页返回物料直接/间接引用；支持 `project_id/bom_id/state/bom_type/version_scope/reference_scope/include_subassemblies`；返回根位置、叶行位号/数量/单位、有效 DNP/启用、当前版本标记、direct/level/per_root_quantity/quantity_issue 与完整路径 |

匹配/数量规则：`internal_code` 精确匹配优先，其次制造商（规范化名称）+MPN 精确匹配；其余通过 `candidates` 人工确认。未匹配、单位不在现有 `UNIT_FAMILIES`、换算结果无法按目标物料 `quantity_scale` 精确表示或需求量溢出的行进入 `pending`，原因码包括 `unmatched_part`、`unit_incompatible`、`quantity_precision`、`quantity_overflow`；多级缺料另有 `child_bom_version_not_locked`、`child_bom_version_missing`、`subassembly_cycle`、`subassembly_depth_exceeded`、`child_bom_unit_invalid`、`bom_item_part_and_child_conflict`，并附路径。DNP 行不进入需求/采购转换，列入 `excluded`。缺料需求 = 每台聚合数量 × 计划数量；实时/预计分别为 `max(0, 需求-可用)` 与 `max(0, 需求-可用-在途)`。子 BOM 行仅接受已发布/已归档版本，父版本发布时写入子版本快照；位号范围展开上限 500。

## 11. 采购需求、订单与收货

采购需求接口：

| 方法/路径 | 说明 |
|---|---|
| `GET /purchase-requests` | 分页查询；支持 `q/state/source_type/project_id/bom_version_id/part_id/sort`；返回需求、已分配、剩余和来源信息 |
| `POST /purchase-requests` | 手工需求：`{part_id,quantity,notes?}`；必须是活跃物料；201 返回详情 |
| `GET /purchase-requests/{id}` | 详情与订单分配列表 |
| `PATCH /purchase-requests/{id}` | 仅 `open` 状态可改 `quantity/notes`；手工需求同时更新 `source_demand_qty` |
| `POST /purchase-requests/{id}/confirm`、`/cancel` | 打开→已确认；已确认但无分配可取消；取消清空去重键，已分配请求不能取消 |
| `POST /purchase-requests/from-low-stock` | `{part_ids?:[...],notes?}`；为当前可用量低于最低库存的活跃物料生成 open 需求；返回 `created` 与 `skipped`（含 `existing_request` 等） |
| `POST /purchase-requests/merge-preview` | `{request_ids,basis}`；只读重算，仅接受已确认请求；按 part 重新聚合并只扣一次共享可用库存/在途；返回源需求、合并前、合并后、订单量、未覆盖量、来源和按剩余量的建议分配 |

采购订单接口：

| 方法/路径 | 说明 |
|---|---|
| `GET /purchase-orders` | 分页查询；支持 `q/state/supplier_id/part_id/ordered_from/ordered_to/sort` |
| `POST /purchase-orders` | 手工创建草稿：`{supplier_id,order_no?,notes?,items:[{part_id,quantity,supplier_part_id?,url?}]}`；供应商须启用；订单号同供应商唯一 |
| `POST /purchase-orders/from-requests` | 经合并预览后直接创建并确认订单：`{supplier_id,order_no?,ordered_at?,notes?,request_ids,basis,channels?:[{part_id,supplier_part_id?,url?}]}`；按计算出的订单量为每 part 建行并写分配；无任何可订数量时 409 |
| `GET /purchase-orders/{id}` | 详情、行项、分配来源与收货历史 |
| `PATCH /purchase-orders/{id}` | 仅草稿可编辑：可改供应商/订单号/备注或整体替换 items；有分配的草稿不能替换行；供应商变更需匹配渠道 |
| `POST /purchase-orders/{id}/confirm` | 草稿→已下单；提交 `{ordered_at?}`；供应商/物料须有效 |
| `POST /purchase-orders/{id}/cancel` | 仅草稿或无任何有效收货的已下单订单；取消把行数量记入 `qty_cancelled` 并保留历史 |
| `POST /purchase-orders/{id}/close` | 仅 `partially_received`；关闭所有剩余待收并进入 `closed_partial`，之后拒绝收货 |
| `POST /purchase-orders/{id}/adjust` | `{items:[{purchase_item_id,quantity}],reason}`；仅 `ordered`/`partially_received`；不得低于已收+取消或已分配量；记录审计 |
| `POST /purchase-orders/{id}/receipts` | `{items:[{purchase_item_id,disposition,quantity,location_id?,lot_code?,external_lot?,mfg_date?,expiry_date?,reason?}],notes?}`；支持 `Idempotency-Key`；返回 `receipt` 与更新后的 `order` |

状态与数量：`draft`、`ordered`、`partially_received`、`received`、`cancelled`、`closed_partial`。订单行保存 `qty_ordered`、`qty_cancelled`、`qty_received`；有效收货 = `qualified + quarantine`，拒收只记录收货行且不改变库存/有效收货。合格品目标库位必须 `normal`，隔离品目标库位必须 `quarantine`；合格/隔离收货必须提供 `location_id` 与 `lot_code`，拒收必须提供 `reason`。同一请求可包含多个订单行、批次、库位和验收结果。超量有效收货、关闭后继续收货、对非可收货状态收货均返回 409。收货、订单数量/状态、批次/结存/流水、审计与幂等记录同事务；任一步失败整体回滚。通用 `POST /inventory/reverse` 不允许冲销带收货关联的流水。

采购需求与订单接口不包含价格、金额、币种或成本字段，也不提供条码、扫码或标签打印。合并订单覆盖的请求分配按剩余请求数量比例分摊，且不超过各请求剩余量。

## 12. API Token 与 Scope

Token 管理接口需要 Cookie 会话（令牌本身不能调用 `/api-tokens`、`/settings`、`/users`、`/audit-logs` 或 Provider 配置/测试接口）。原始令牌只在创建响应中出现一次，数据库只保存 SHA-256 摘要和前缀。

| Scope | 含义 | 额外 RBAC 前提 |
|---|---|---|
| `materials:read` | 读取物料、分类/参数模板、制造商/供应商/标签、外部候选查询/对比 | 无（需已登录用户） |
| `materials:write` | 创建/修改物料、分类、参数模板、制造商/供应商、外部候选应用/建档 | `material.edit` |
| `inventory:read` | 读取库位、批次、结存、流水、仪表盘 | 无 |
| `inventory:write` | 入库、出库、移库、盘点、冲销、库位/批次维护、仪表盘 | `inventory.write` |
| `projects:read` | 读取项目、BOM、版本/树/差异、校验、子 BOM/物料使用、单根/多根备料分析 | 无 |
| `projects:write` | 项目/BOM/版本/行维护与发布 | `bom.write` |
| `purchase:read` | 读取采购需求、订单、收货与在途 | 无 |
| `purchase:write` | 采购需求、订单、确认/取消/关闭/调整、收货 | `purchase.write` |
| `attachments:read` | 附件列表、下载、预览 | 无 |
| `attachments:write` | 上传附件、创建外链、删除关联 | `material.edit` |
| `data:import` | 预览/提交导入任务、读取 BOM 导入模板（保存/删除模板还需 `projects:write` 与 `bom.write`） | 按导入类型由服务端校验 `material.edit`/`inventory.write`/`bom.write` |
| `data:export` | 导出物料、库存、流水、BOM/多级 BOM/Where-used、缺料、采购（另需被导出资源的读取 Scope） | 无 |

实际访问同时满足：Token 有效、未撤销、未过期、所属用户为 active、用户当前 RBAC 允许、Token Scope 允许。导出接口需要 `data:export` **加上**对应资源的读取 Scope（`exports/parts` → `materials:read`，`exports/stock`/`movements` → `inventory:read`，`exports/bom`/`bom-hierarchy`/`bom-exploded`/`bom-aggregate`/`bom-diff`/`shortage` → `projects:read`，`exports/where-used` → `materials:read`，`exports/purchase-*` → `purchase:read`）；仪表盘聚合四个领域，需要同时具备四个读取 Scope。用户降权、禁用或角色变化在下一次请求立即生效。`system.admin` 不可授予任何 Token。每用户最多 100 个未撤销 Token。Token 的 `last_used_at` 最多每 60 秒更新一次。

## 13. 外部物料 Provider（API-01～04）

外部 Provider 是可选增强；不可用时所有本地接口保持可用。凭据只从服务端环境变量/密钥文件读取；API 只返回配置状态和脱敏后的最近错误。所有候选查询需要 `materials:read`，应用/建档需要 `materials:write`（并由 RBAC 检查 `material.edit`）。Provider 配置/连接测试仅 Admin。

| 方法/路径 | 说明 |
|---|---|
| `GET /external/providers` | Provider 列表：`key/name/configured/enabled/available/credential_source/required_configuration`（仅变量名）、超时、限流、缓存 TTL、能力、最近成功/错误（错误码与脱敏消息） |
| `PATCH /external/providers/{provider}` | Admin：`{enabled?, timeout_seconds?, rate_limit_per_minute?, cache_ttl_seconds?}`；未配置凭据时禁止启用；写审计 `external_provider.update` |
| `POST /external/providers/{provider}/test` | Admin 连接测试（真实调用 Provider）；返回 `{ok,code,message,latency_ms,checked_at,candidates_found}`；写审计 `external_provider.test` |
| `GET /external/search` | 查询参数 `provider` 必填，`mpn`/`sku`/`keyword` 至少一个，可选 `manufacturer`、`page`、`page_size`（上限由配置，默认 50）。返回 `{provider,page,page_size,total,items,queried_at,cached}`；每个候选含 `snapshot_id` |
| `GET /external/{provider}/items/{external_id}` | 按外部物料 ID 查询详情，返回候选及新的 `snapshot_id` |
| `POST /external/map` | `{snapshot_id, category_id}`：把候选技术参数映射到该分类及上级分类已有参数模板；不匹配/单位冲突/精度不足等返回状态与原因 |
| `POST /external/compare` | `{part_id, snapshot_id}`：并排字段差异与参数映射；返回当前 `revision`、本地/外部值、`different`、`selectable`、需明确确认的关键字段、参数映射状态、重复候选与建议本地制造商 ID |
| `POST /external/apply` | `{part_id, snapshot_id, revision, fields: [...], parameter_indexes: [...], manufacturer_id?}`：只应用明确选择的字段/参数；行为见下 |
| `POST /external/parts` | `{snapshot_id, part: <PartCreate>, applied_fields: [...]}`：经现有物料创建校验与查重流程建档，并在同一事务记录来源；不自动创建分类或参数模板 |

统一候选字段：Provider、外部 ID、MPN、名称、制造商、描述、封装、分类候选、技术参数（原始值、标准化数值、单位）、Datasheet URL、产品页 URL、图片 URL、供应商 SKU、来源、查询时间；缺失字段为 `null`，不生成虚假值。不读取/不返回价格、币种、成本或供应商库存字段。参数数值仅在十进制数字与单位明确时标准化；`mOhm`/`MOhm`、`H`/`h` 等歧义保留原文，单位不匹配时不可应用；不自动创建/覆盖参数模板。

应用规则：

- 服务端重新计算差异和参数映射；默认不覆盖任何已存在字段，空外部值不能覆盖非空本地字段（`external_field_empty`）。
- 仅允许修改名称、制造商、MPN、封装、描述和已映射参数；不修改分类、单位、精度、库存、批次、流水、BOM/采购记录。
- `revision` 不匹配返回 `409 part_revision_conflict`，不修改数据。
- 参数单位不兼容/未映射/精度不足返回 `422 external_parameter_not_applicable` 或 `external_parameter_not_mapped`；没有任何选择返回 `422 external_nothing_selected`；未解析制造商返回 `422 manufacturer_required`（可先创建或提供 `manufacturer_id`）。
- 成功应用写审计 `external_data.update` / `external_data.create`，并写 `external_data_records`（Provider、外部 ID、来源 URL、查询时间、应用时间、操作者、动作、应用字段）；只保存元数据，不保存供应商原始载荷。物料详情的 `external_sources` 返回最近 20 条。
- Datasheet/图片/产品页不会自动下载或抓取；前端可经人工确认用 `POST /parts/{id}/attachments` 保存为既有外部链接附件。
- Provider 故障错误码：`provider_not_configured`、`provider_disabled`（503）、`provider_auth_failed`（502）、`provider_rate_limited`（429，带 `Retry-After`）、`provider_timeout`（504）、`provider_unreachable`（502，含 DNS/连接）、`provider_upstream_error`（502）、`provider_invalid_response`（502）、`provider_not_found`（404）。错误体只含 Provider 与安全错误类型，不含凭据或上游原始响应。快照过期返回 `404 external_snapshot_expired`。HTTP 请求在数据库事务外执行；响应缓存和本机限流为单进程内存实现。

首个适配器为 DigiKey Product Search API v4（OAuth2 client credentials，`PARTSTOW_DIGIKEY_CLIENT_ID` + `PARTSTOW_DIGIKEY_CLIENT_SECRET`/`_FILE`）。真实凭据联网验证尚未完成，详见 [ADR-0004](decisions/ADR-0004-external-material-providers.md) 与 [V1.0.0 验收报告](acceptance-v1.0.0.md)。

## 14. 完整调用示例（均为已实现接口）

```bash
export PARTSTOW_URL="https://parts.example.com"

# 1) 浏览器会话登录（示例）；后续 JSON 请求需要 X-CSRF-Token
curl -sS -c cookies.txt -X POST "$PARTSTOW_URL/api/v1/auth/local/login" \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"<PASSWORD>"}'

# 2) 创建 API Token（使用登录响应中的 csrf_token；原始令牌只返回一次）
curl -sS -b cookies.txt -X POST "$PARTSTOW_URL/api/v1/api-tokens" \
  -H 'Content-Type: application/json' -H "X-CSRF-Token: $CSRF_TOKEN" \
  -d '{"name":"ci-export","scopes":["materials:read","inventory:read","data:export"],"expires_in_days":90}'

export PARTSTOW_TOKEN="pst_..."
# 3) 物料查询/筛选/分页（Bearer Token）
curl -sS "$PARTSTOW_URL/api/v1/parts?q=10k&manufacturer_id=<UUID>&page=1&page_size=20" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN"

# 4) 手工物料建档（需要 materials:write）
curl -sS -X POST "$PARTSTOW_URL/api/v1/parts" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"C3M0032120K","category_id":"<CATEGORY_UUID>","manufacturer_id":"<MANUFACTURER_UUID>","mpn":"C3M0032120K","package":"TO-247-4","base_unit":"pcs","quantity_scale":0,"parameters":[{"definition_id":"<PARAM_DEF_UUID>","value":"1200","unit":"V"}]}'

# 5) 库存查询（需要 inventory:read）
curl -sS "$PARTSTOW_URL/api/v1/stock?part_id=<PART_UUID>&page=1&page_size=20" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN"

# 6) 项目、BOM 与缺料分析（需要 projects:read）
curl -sS "$PARTSTOW_URL/api/v1/projects?page=1&page_size=20" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN"
curl -sS "$PARTSTOW_URL/api/v1/boms/<BOM_UUID>" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN"
curl -sS "$PARTSTOW_URL/api/v1/bom-versions/<VERSION_UUID>/shortage?planned_quantity=5" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN"

# 7) 采购订单查询（需要 purchase:read）
curl -sS "$PARTSTOW_URL/api/v1/purchase-orders?state=ordered&page=1&page_size=20" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN"

# 8) 导出物料 CSV / Excel（需要 data:export）
curl -sS "$PARTSTOW_URL/api/v1/exports/parts?format=csv" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN" -o parts.csv
curl -sS "$PARTSTOW_URL/api/v1/exports/parts?format=xlsx" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN" -o parts.xlsx

# 9) 外部候选查询（Provider 需已配置并启用；需要 materials:read）
curl -sS "$PARTSTOW_URL/api/v1/external/search?provider=digikey&mpn=RC0603FR-0710KL" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN"
```

库存写入、采购收货等接口的完整字段与幂等头见第 6、11 节；Swagger UI `GET /api/docs` 与 OpenAPI `GET /api/openapi.json` 提供全部请求/响应 Schema、Bearer/会话安全声明、错误信封和权限说明。

## 15. 尚未实现或未验证（后续版本/外部环境）

- 真实供应商 API / 真实 AI Provider 凭据联网验收（适配器与契约测试已完成；API-02/AI Provider 不得仅凭 Mock 标记验收通过）。
- 库存预留、邮件低库存通知、国际化、主题（P3，待确认；出站 Webhook 低库存通知已由 v1.1.0 实现）。
- 采购收货的独立冲销/更正流程（当前通用冲销接口明确拒绝收货关联流水）。
- Docker 镜像构建/启动、反向代理组合、Docker 空库/升级、真实 Authelia/目标 MCP 客户端兼容性、独立安全审计与生产环境恢复演练仍待目标环境验证；本开发环境 Docker 守护进程不可用。

采购不记录价格、金额、币种或成本；本 API 也不提供条码/二维码/标签打印。

## 16. AI 与器件比较（v1.1.0）

AI 端点默认要求登录（Cookie 会话或具备相应 Scope 的 API Token）；AI 配置修改/测试要求 Admin。所有 AI 任务输入需要 `confirm_send: true`，否则返回 `422 ai_confirmation_required`。AI 输出不直接写入业务表，写入仍由现有 PartService 校验。

| 方法与路径 | 说明 |
|---|---|
| `GET /ai/info` | 登录用户可读的 AI 可用状态、能力、数据处理策略与限制（不含凭据/任务模型/API Base） |
| `GET /ai/config` | 管理员读取 Provider 配置/能力/限制/任务模型；不返回 API Key |
| `PATCH /ai/config` | 管理员修改启用状态、任务模型覆盖和数据处理策略；不修改凭据 |
| `POST /ai/config/test` | 管理员执行连接测试；生成连接测试任务并记录执行结果/用量 |
| `GET /ai/jobs` | 当前用户的 AI 任务分页；Admin 可查看全部 |
| `GET /ai/jobs/{job_id}` | 任务状态、错误、结果（仅属于当前用户或 Admin） |
| `POST /ai/part-candidates` | 智能建档候选任务：MPN/SKU/描述/可选 Datasheet（需 part_id）/可选分类；返回 202 任务 |
| `POST /ai/datasheets/parse` | Datasheet PDF 解析任务：part_id + attachment_id；返回 202 任务 |
| `GET /ai/extractions` | 分页查询参数候选；可按 part_id/job_id/status 过滤 |
| `PATCH /ai/extractions/{candidate_id}` | 审核候选：批准/拒绝/待定、值类型、规范化值/单位、参数定义映射、变体确认和备注；批准前必须已映射、规范化且具备页码/证据 |
| `POST /ai/extractions/apply` | 人工确认的参数写入物料：`{part_id, candidate_ids, revision}`；全部候选须已批准、无变体冲突、属于物料分类定义；事务内更新物料并标记已应用 |
| `POST /ai/search` | 自然语言查询：`{query, confirm_send, limit}`；返回结构化条件与真实查询结果；未知/歧义字段/参数/单位拒绝，不执行任意 SQL |
| `POST /ai/compare-summary` | 基于确定性比较结果生成可选 AI 摘要：`{part_ids, parameter_keys?, criteria?, package?, min_available?, confirm_send}` |
| `POST /compare/parts` | 确定性器件比较（不依赖 AI）：`{part_ids (2-10), parameter_keys?, criteria?, package?, min_available?}`；返回部件、参数对齐、测试条件、库存与条件判定 |

- `PartCreate`/`PartUpdate` 新增可选 `ai_source: {job_id, applied_fields: [...]}`，只用于从 AI 候选表单应用后的来源追溯；服务端校验任务存在、已成功完成、属于当前用户，并写 `external_data_records(provider="ai", external_id=job_id)` 与审计。未知/伪造任务返回 `422 ai_job_not_available`。
- 候选输出/审核错误码：`ai_job_not_found`、`ai_confirmation_required`、`ai_job_not_available`、`candidate_not_found`、`candidate_not_approved`、`candidate_unmapped`、`candidate_variant_conflict`、`candidate_invalid_value`、`candidate_missing_evidence`、`candidate_definition_invalid`、`candidate_duplicate_definition`、`candidate_part_mismatch`。AI Provider 错误：`ai_not_configured`（409）、`ai_disabled`（409）、`ai_timeout`、`ai_provider_unavailable`、`ai_rate_limited`、`ai_auth_failed`、`ai_model_or_endpoint_not_found`、`ai_request_rejected`、`ai_invalid_json`、`ai_schema_invalid` 等；失败任务保留 `error_code/error_message` 与用量。
- 资源限制：`ai_max_input_chars`、`ai_max_output_tokens`、`ai_max_pdf_pages`、`ai_max_pdf_bytes`、任务输入/输出大小与保留期；PDF 当前仅支持文本层，OCR/视觉未启用。AI Provider 凭据/Base/Key 只在服务端配置；`/ai/info` 与普通响应不返回凭据。
- 单位：比较/参数过滤以本地定义单位族计算；AI 单位别名（如 mΩ）在服务端转换；未知或不兼容单位不会被猜测为可写值。
- 器件比较中，同一参数存在不同已批准 Datasheet 测试条件时标记 `comparable=false`，原因如 `test_condition_mismatch`；缺失定义/值/`no_values` 不视为相等。

## 17. Webhook（v1.1.0）

所有 `/webhooks` 管理端点均要求 Cookie 会话的 `system.admin`；API Token 禁止访问。唯一管理页测试投递返回结果并写入投递历史。

| 方法与路径 | 说明 |
|---|---|
| `GET /webhooks/events` | 支持的业务事件及说明 |
| `GET/POST /webhooks/subscriptions` | 列出/创建订阅；创建响应返回一次签名密钥与警告；支持事件、分类/制造商/物料/项目过滤、超时、最大尝试次数、初始退避、启用 |
| `GET/PATCH/DELETE /webhooks/subscriptions/{id}` | 读取（不含密钥）/更新/删除；更新 `secret` 可轮换（列表不显示）；删除会级联删除该订阅的投递记录 |
| `POST /webhooks/subscriptions/{id}/rotate-secret` | 轮换签名密钥并仅返回一次 |
| `POST /webhooks/subscriptions/{id}/test` | 同步测试投递并记录结果；不执行任何业务写入 |
| `GET /webhooks/deliveries` | 分页投递历史：订阅、状态、事件类型过滤；含尝试次数、状态码、失败原因、下次重试时间 |
| `POST /webhooks/deliveries/{id}/retry` | 手工重发失败投递；不重新执行原业务；处理中或已成功投递拒绝 |
| `GET /webhooks/deliveries/{id}` | 投递详情（含事件载荷；不返回签名密钥） |

签名算法：`X-PartStow-Signature: sha256=<hex(HMAC_SHA256(secret, X-PartStow-Timestamp + "." + raw_request_body))>`；请求体为 UTF-8 JSON 原始字节，不重新格式化。请求头还包括 `X-PartStow-Event-Id`、`X-PartStow-Event-Type`、`X-PartStow-Timestamp`（Unix 秒）。建议接收端按 `event_id` 去重。测试投递事件类型为 `webhook.test`，不与业务事件订阅混淆。

事件信封：`event_id`、`event_type`、`schema_version`、`occurred_at`、`object_type`、`object_id`、`request_id`、`data`。至少一次投递；2xx 成功；3xx 不跟随并视为永久失败；4xx（除 408/429）永久失败；408/429/5xx/超时/网络错误可临时重试；超过订阅最大尝试次数标记 failed。Worker 通过数据库锁/条件更新认领，应用重启可恢复待处理/过期锁记录。SSRF 目标校验在创建、更新、测试和投递时执行；默认公网地址、受控端口；内网主机需 `PARTSTOW_WEBHOOK_ALLOWED_HOSTS` 明确加入。签名密钥用 `PARTSTOW_SECRET_KEY` 派生 Fernet 密钥加密；更换应用密钥后需重新设置订阅密钥。

## 18. MCP（v1.1.0）

- MCP 服务端点为 `/mcp`（也接受 `/mcp/`），Streamable HTTP、无状态 JSON 响应；默认关闭。管理端点在 `/api/v1/mcp/status` 与 `/api/v1/mcp/settings`（Admin 会话，Token 禁止）。
- 认证：`Authorization: Bearer <PartStow API Token>`；每次 HTTP 请求与 Tool/Resource 调用重新校验 Token、用户状态、RBAC 与 Scope。Tool/Resource 所需 Scope 分别为：materials:read（物料/参数/比较/替代/低库存/物料使用）、attachments:read（Datasheet 链接）、inventory:read（库存/库位）、projects:read（项目/BOM/缺料）、purchase:read（采购/在途）；具体见 `/api/v1/mcp/status` 与系统管理 MCP 页。当前实现**不是**完整标准 OAuth Resource Server，只兼容可设置自定义 Bearer 的 MCP 客户端；OAuth discovery 客户端需网关或后续实现。
- 只读 Tools（22 个）：search_parts、get_part、get_part_parameters、compare_parts、get_alternative_parts、get_datasheet_links、get_stock、get_stock_locations、get_low_stock_parts、list_projects、get_project、list_boms、get_bom、compare_bom_versions、get_bom_tree、explode_bom、get_bom_usage、analyze_shortage、analyze_bom_plan、list_purchase_orders、get_incoming_stock、get_part_usage。`get_part_usage` 支持 `include_subassemblies` 并同时返回 `project_references` 与 `where_used`；`compare_bom_versions` 支持跨 BOM 与计划数量影响；`get_bom_tree`/`explode_bom`/`get_bom_usage`/`analyze_bom_plan` 提供树、有效叶子、子 BOM 父级与多根计划只读视图。无写入工具、无 SQL、无文件/命令工具。
- Resources 模板（8 个）：`partstow://parts/{id}`、`partstow://parts/{id}/parameters`、`partstow://parts/{id}/stock`、`partstow://projects/{id}`、`partstow://boms/{id}/versions/{version}`、`partstow://boms/{bom_id}/versions/{base}/diff/{other}`、`partstow://boms/{bom_id}/versions/{version}/tree`、`partstow://boms/{bom_id}/usage`；与 Tools 共用权限/审计包装。
- Prompts：compare_power_devices、analyze_project_shortage、find_alternative_stock、review_bom、procurement_progress_summary；不读取业务数据或凭据。
- 限制：每 Token 每分钟 `PARTSTOW_MCP_RATE_LIMIT_PER_MINUTE` 请求、最大并发 `PARTSTOW_MCP_MAX_CONCURRENCY`、请求体 `PARTSTOW_MCP_MAX_REQUEST_BODY_BYTES`、工具分页上限 50；支持 HTTP Host/DNS rebinding 校验、审计记录工具/身份/时间/结果/request_id，不记录凭据或完整敏感数据。
- 真实 Authelia 与商业/目标 MCP 客户端兼容性未验证；已验证官方 MCP Python SDK 客户端通过真实 HTTP 完成初始化、工具列表/调用、Resource 读取和 Prompt 获取。

## 19. BOM Engineering（v1.2.0）

### 19.1 新字段与兼容性

- BOM 工程属性：`BomView` 新增 `description/bom_type/design_revision/pcb_revision/git_url/eda_url/doc_url/maintainer_id/maintainer_username/created_by/created_by_username/status/current_version_id/current_version/version_count/subassembly_count/parent_reference_count`；`BomCreate/BomUpdate/BomCopyRequest` 支持对应字段。
- BOM 版本：`BomVersionSummary`/`BomVersionDetail` 新增 `previous_version_id/previous_version/design_revision/doc_url/revision`；`BomVersionCreate` 支持前序版本/设计版本/文档；`PUT/PATCH` 支持 `expected_revision`。
- BOM 明细：`BomItemView` 新增 `raw_description/raw_supplier/raw_supplier_sku/note/source/line_no/enabled/origin_item_id/warnings`；`BomItemCreate/Update` 支持对应字段与 `expected_revision`。`BomItemBatchRequest` 支持 `expected_revision`。
- `BomView` 的 `subassembly_count` 是当前版本子 BOM 行数，`parent_reference_count` 是所有版本被子 BOM 引用的直接父行数；只是列表摘要，不替代 Where-used 详情。
- `ShortageView` 新增 `ready_now/ready_projected`；`ShortagePartView` 新增 `stock_lots`；`ShortageSourceView` 新增 `root_multiplier`；`ShortagePathStep` 新增 `enabled`。
- `WhereUsedView` 新增 `bom_type/is_current_version/enabled`；导入预览/提交结果新增模板、工作表、匹配统计、增量差异、删除行数字段；详情见第 8 节。
- 既有字段保留；客户端可忽略追加字段。版本差异由同 BOM 扩展为允许跨 BOM，使用 `base_bom_*`/`other_bom_*` 明确两侧；同 BOM 结果不变。

### 19.2 BOM 工程属性、复制与归档

| 方法/路径 | 说明 |
|---|---|
| `GET /boms` | 全局 BOM 分页列表；支持 `q/project_id/bom_type/status/sort`；搜索 BOM 编号/名称/描述/项目编号/项目名称；返回工程属性、当前版本、依赖计数与版本摘要 |
| `GET /boms/{id}`、`PATCH /boms/{id}` | 读取/修改 BOM 工程属性；修改容器不改变已发布版本内容；项目归档或 BOM 归档时服务层拒绝相关写操作 |
| `POST /boms/{id}/archive`、`POST /boms/{id}/unarchive` | 归档/恢复 BOM；归档后 409 `bom_archived` 阻止新建版本/编辑/发布，仍可读、分析、升级评估与导出 |
| `POST /boms/{id}/copy` | `{project_id, code, name, version, source_version_id?, note?, description?, bom_type?, ...}`；目标项目必须 active；创建独立 BOM 与草稿版本，复制明细时保留已发布快照与 `origin_item_id`，不修改源 BOM |
| `GET /boms/{id}/where-used` | 子 BOM 父级引用分页；支持 `version_id/project_id/state/bom_type/include_indirect/outdated_only`；返回根位置/路径、引用版本/最新版本/outdated、直接/间接、DNP/停用与父级版本 |
| `POST /boms/{id}/versions` | `{version, copy_from_version_id?, note?, previous_version_id?, design_revision?, doc_url?}`；新建草稿版本，复制保留快照/稳定身份；未指定 `previous_version_id` 时取复制来源或最新版本；版本号同 BOM 唯一 |
| `PATCH /bom-versions/{id}` | 草稿可修改版本号、说明、设计版本、文档；成功后修订号递增并截断旧快照；发布/归档版本 409 `bom_version_locked` |
| `POST /bom-versions/{id}/release`、`POST /bom-versions/{id}/archive` | 发布前执行校验；发布/归档锁定，写入匹配物料与子版本快照；释放/归档事件进入 Outbox |
| `GET /bom-versions/{id}/validation` | 发布前校验结果 `{ok, errors[], warnings[]}`；错误包括项目/BOM 归档、空版本、位号重复、物料/子 BOM 互斥、子版本未锁定/缺失/循环/单位；警告含未匹配、单位不兼容、数量精度、位号数量不一致 |
| `GET /bom-versions/{id}/tree?planned_quantity=N` | 多级 BOM 树；固定子版本、每根乘数/每根用量、单位问题、DNP/停用状态，`node_count/max_depth/truncated/issues`；不会把循环/坏依赖静默当作正常 |
| `GET /bom-versions/{id}/subassembly-upgrades` | 子 BOM 行当前固定版本与较新的已发布版本候选、差异摘要；应用升级使用明细 PATCH（仅草稿） |
| `GET /bom-versions/{id}/diff?other_version_id=&planned_quantity=N` | 版本差异（可跨 BOM）；`summary/changes` 以及 `impact`（需求/缺口/新短缺、父级引用、采购申请、pending/excluded 数）；复制/缺失/歧义按确定性规则匹配 |
| `GET /bom-versions/{id}/shortage?planned_quantity=N` | 单根缺料分析；多级展开、固定精度、DNP/停用排除、库存批次、待处理原因/路径、根乘数、齐套标记 |
| `POST /bom-versions/{id}/purchase-requests` | 单根缺料转采购；`purchase.write`；body `{planned_quantity,basis,items?,notes?}`；去重键沿用版本/计划/物料 |
| `POST /shortage-plans/analyze` | 备料计划只读分析；body `{roots:[{bom_version_id,planned_quantity}],confirm_overlap?}`；返回根计划、聚合需求、来源、批次/库位、齐套、重叠告警、待处理/排除；相同/祖孙根计划无确认返回 409 `bom_plan_overlap` |
| `POST /purchase-requests/from-shortage-plan` | 多根计划转采购；`purchase.write`；body 在上述基础上加 `{basis,items?,notes?}`；每物料生成一条并按计划签名去重，来源记录全部根/路径/根乘数；重复计划 409 `purchase_request_exists` |
| 既有子版本选项/导入/导出端点 | 子版本选项为 `GET /bom-versions/options`；BOM 导入仍只写草稿版本 |

### 19.3 位号、DNP、启用与数量规则

- 位号输入以逗号/空白/分号分隔；`R1-R3`、`R1..R3`、`R1~R3` 展开；范围两端前缀一致、结束不小于开始、单行最多 500；错误码 `invalid_designator_range`、`designators_too_many`、`duplicate_bom_designator`。位号唯一性限定在 BOM 版本内，不同 BOM/项目可有相同位号。
- `dnp` 与 `enabled` 默认 true/false 语义：DNP 不贴片，停用不参与需求；两者都保留在 BOM/差异/导出中，缺料计算跳过并分别列入 `excluded` 的 `dnp`/`disabled` 原因。批量/导入/编辑都执行最终状态位号唯一性校验。
- 数量使用固定精度十进制与明确单位；缺料换算到物料基准单位，无法精确表示进入 pending（`unit_incompatible`/`quantity_precision`/`quantity_overflow`），不按零处理。子 BOM 行只接受计数单位。
- 导入字段 `line_no` 为非负整数、`enabled` 接受常见启用/停用布尔文本；非法值使该行不可提交。

### 19.4 子 BOM、版本与差异

- 子 BOM 行固定引用 `child_bom_version_id`，与 `part_id` 互斥；仅 `released`/`archived` 可引用（否则 `child_bom_version_not_locked`/`child_bom_version_not_found`），禁止自引用/循环（`child_bom_cycle`）并限制深度 32；子 BOM 行单位须为 `pcs/set/pair/assembly/assy/ea/unit`。
- 父版本发布时重新校验子版本并写 `child_snapshot`；复制父版本时保留快照；子版本发布/归档后内容不可修改。子 BOM Where-used 会向上提供父级路径；升级候选只显示较新的已发布版本。
- 版本差异 `BomVersionDiffView` 包含 `base_bom_*`/`other_bom_*`、`planned_quantity`、`summary`、`changes`、`impact`（`parts`、`new_shortage_part_ids`、`parent_references`、`purchase_requests`、pending/excluded 数）；`change_type` 为 added/removed/changed。

### 19.5 多级缺料与采购来源

- 递归展开固定子版本；每级乘数随 `root_multiplier` 返回；叶行先精确换算到物料基础单位/固定精度，再汇总；最终需求超出固定精度或节点/时间限制进入 pending 并带路径，且 `ready_*` 不成立。
- `sources` 每条路径从根到叶，步骤含项目/BOM/版本/状态/行/位号/数量/单位/启用/DNP/子版本引用；`per_unit_quantity` 为每台根用量，`root_multiplier` 为路径乘数。库存/在途/库存批次/可用量按叶物料全局聚合一次。
- 单根转化 `source_ref.bom_items` 保留既有字段；多根计划转化额外返回 `roots[]`（项目/BOM/版本/计划数量）与每条来源行的根乘数；供应商/项目/版本字段在单根时保留，多根时按适用范围置空。合并/已分配口径与 v1.1.0 相同。
- 多根计划重叠（同一版本或祖孙包含）先返回 409 与 `details.overlap_warnings`，用户确认 `confirm_overlap=true` 后才合并；合并采用计划签名哈希防止相同计划重复生成采购申请。

### 19.6 导出

- 原始 BOM：工程属性/版本/明细/DNP/启用/原始字段/快照。
- 层级 BOM：`bom-hierarchy` 全层级/固定子版本/路径/每层数量。
- 展开 BOM：`bom-exploded` 有效叶子行/来源路径/累计需求；要求 `planned_quantity`。
- 聚合 BOM：`bom-aggregate` 按物料聚合需求/库存/在途/缺口；要求 `planned_quantity`。
- 版本差异：`bom-diff` 行变化与需求/父级/采购影响；要求 `planned_quantity` 与 `other_version_id`。
- 缺料/Where-used/采购来源：沿用 `shortage`/`where-used`/`purchase-requests` 并增加新字段；DNP/停用默认不进入实际用料和采购导出；所有字符串做公式注入前缀保护。

### 19.7 AI

- `POST /ai/search` 继续支持 `parts|projects|shortage|purchase_orders|part_usage|bom_diff`；`bom_diff` 校验项目、BOM、两个版本并调用差异服务。
- `POST /ai/bom-diff-summary`：`{base_version_id,other_version_id,planned_quantity?,confirm_send}`；返回版本差异摘要（`summary/key_changes/risks/caveats/missing_information`）。
- `POST /ai/bom-shortage-summary`：`{bom_version_id,planned_quantity?,confirm_send}`；返回缺料摘要。
- `POST /ai/import-summary`：`{import_job_id,confirm_send}`；返回导入错误/告警摘要。
- `POST /ai/bom-item-candidates`：`{bom_item_id,category_id?,instructions?,confirm_send}`；以 BOM 行原始标识创建现有 AI 物料候选任务；只读建议，不自动建档/修改 BOM。
- 所有 AI 摘要请求必须确认发送，复用现有 Provider/任务模型/凭据/审计；输出通过 Schema 校验；不做自动写入。BOM 未匹配行在前端也可带入原始数据进入既有物料智能建档候选流程。

### 19.8 MCP 与 Webhook

- MCP 只读工具新增 `compare_bom_versions`、`get_bom_tree`、`explode_bom`、`get_bom_usage`、`analyze_bom_plan`（共 22 个）；`get_bom_diff` 已改名并移除，调用方应使用 `compare_bom_versions`。`get_bom_usage` 查询子 BOM 父级引用；`analyze_bom_plan` 支持 1–20 个根计划与 `confirm_overlap`。
- MCP 新增 Resource 模板：`partstow://boms/{bom_id}/versions/{version}/tree`、`partstow://boms/{bom_id}/usage`（共 8 个 Resource 模板）；工具/资源均重新校验 Token/角色/Scope 并审计。
- Webhook 事件：
  - `bom.version.created`：新版本创建成功（含复制来源与说明）；
  - `bom.version.archived`：版本归档成功；
  - `bom.items.changed`：明细批量编辑成功（`created/updated/deleted` 计数）；
  - 既有 `bom.published` 载荷新增 `child_bom_version_ids`。
  事件经事务型 Outbox、订阅过滤、签名/重试/SSRF 规则不变；载荷不包含密钥/凭据。
