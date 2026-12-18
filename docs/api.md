# PartStow — REST API

> 状态：V0.2.0 Workflow 已在开发树实现，尚未提交、创建 tag 或正式发布。运行时 OpenAPI 位于 `GET /api/openapi.json`，Swagger UI 位于 `GET /api/docs`。本文记录当前开发树已交付资源；外部物料 API、API Token、库存预留、通知等后续版本接口不在本版本中。

## 1. 通用约定

- 所有接口以 `/api/v1` 为前缀，除 `/health/*`、`/meta`、认证入口和 `/auth/oidc/callback` 外均要求登录会话。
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
- 状态冲突、版本冲突、重复唯一键等返回 `409`；输入校验失败返回 `422`；未登录 `401`；无权限 `403`；不存在 `404`；上传过大 `413`；登录失败过多次 `429`。
- 权限：所有读取接口（包括搜索、缺料分析、合并预览、导出和附件下载/预览）要求已登录。项目/BOM 写接口与 BOM 导入需要 `bom.write`；采购需求/订单/收货写接口及缺料转采购需求需要 `purchase.write`；库存写入、项目领用仍需要 `inventory.write`。Admin/Editor 拥有 `bom.write` 与 `purchase.write`；Operator/Viewer 对 BOM/采购只读。
- 采购不保存价格、金额、币种或成本字段。所有数量使用十进制字符串，单位另行返回，禁止二进制浮点。

## 2. 健康与元信息

| 方法/路径 | 说明 |
|---|---|
| `GET /health/live` | 进程存活，不访问数据库 |
| `GET /health/ready` | 检查数据库连接与数据目录可写；不就绪返回 503 |
| `GET /meta` | 应用版本、时区、OIDC 是否启用、角色、单位族、导入/上传限制；不需要登录 |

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

`options` 字段：

```json
{
  "field_mapping": {"源列名": "目标字段", "Vds": "param:vds"},
  "mode": "create",
  "match_field": "internal_code",
  "update_fields": ["name", "package"],
  "bom_version_id": "可选，仅 bom 导入；目标必须是草稿版本"
}
```

- 支持 `.csv`（UTF-8，带/不带 BOM）与 `.xlsx`（首个工作表）。
- 未提供 `field_mapping` 时按中英文列名别名自动映射；物料创建模式还会把匹配某个参数 `key` 的列自动映射为 `param:<key>`。显式映射必须包含所需字段。
- `parts` 创建模式必需映射 `name`、`category_code`、`base_unit`；可选 `internal_code/manufacturer/mpn/package/description/quantity_scale/min_stock/tags/status`。
- `parts` 更新模式要求 `update_fields` 非空，支持 `name/manufacturer/mpn/package/description/min_stock/tags/status`；不支持在导入中修改分类、基础单位、quantity_scale 或动态参数。匹配字段由 `match_field` 决定：`internal_code` 或 `manufacturer_mpn`。
- `parts` 创建模式可用 `param:<key>` 目标字段导入该分类有效模板中的参数值。数值单元格可为 `650`（按基础单位）或 `0.65 kV`（同单位族换算）；布尔接受 `true/false/1/0/yes/no`；枚举须为配置选项之一；文本为字符串。必填参数未提供时该行会报 `required_parameters_missing`，未知参数 key 报 `unknown_parameter_for_category:<key>`，类型/范围/单位校验失败报 `invalid_parameter_value`。数值范围/单位/选项仍由服务端分类模板校验。
- 分类与制造商必须预先存在且启用；导入不会自动创建新分类或新制造商。标签可自动创建。
- 重复内部编号、文件中重复行、同制造商+MPN 候选均会在预览中报错/提示；创建模式不隐式合并。
- 期初库存必需映射 `internal_code`、`location_code`、`lot_code`、`quantity`；可选外部批号/来源/日期/备注。提交时通过 Inventory Service 生成真实入库流水，并在流水中记录 `import_job_id` 与行号；同一导入文件哈希不能重复提交。
- BOM 导入只支持创建模式，要求 `bom_version_id` 指向草稿版本（项目未归档）；必需映射 `quantity`，并且至少映射 `internal_code/mpn/name/designators` 中一个。支持 AD 常见列：`Designator`、`MPN`、`Comment`（映射 name）、`Footprint`（映射 package）、`Quantity`、`Manufacturer`、`Unit`、内部料号等。
- BOM 导入匹配按内部编号精确匹配 → 制造商+MPN 精确匹配 → 候选人工确认；模糊名称不自动绑定。歧义或未匹配行仍保留，候选物料放在预览行 `data.candidates`，告警如 `ambiguous_manufacturer_mpn`、`candidate_selection_required`、`no_part_match`；提交后可在 BOM 编辑器人工匹配。重复位号（含版本中已有位号）和非法数量使该行不可提交；单位与目标物料不可换算时给出 `unit_incompatible` 告警但仍保留原始行，缺料分析会将其列为待处理。BOM 导入会记录 job 类型 `bom`，提交后的行引用写入提交结果与审计。
- 导入在进程内同步执行；无 Redis/消息队列。文件保存在数据目录的 `imports/temporary/`。

### 导出

| 方法/路径 | 说明 |
|---|---|
| `GET /exports/parts` | 物料导出；过滤参数与 `/parts` 一致（`q/category_id/manufacturer_id/tag/package/status/location_id/stock_status/parameter_filters`） |
| `GET /exports/stock` | 结存导出；过滤参数与 `/stock` 一致 |
| `GET /exports/movements` | 流水导出；过滤参数与 `/movements` 一致（`type` 为筛选别名） |
| `GET /exports/bom` | BOM 版本导出；必须提供 `bom_version_id`；保留版本、原始位号、原始字段、命中物料、数量/单位/精度和参数快照 JSON |
| `GET /exports/shortage` | 缺料结果导出；必须提供 `bom_version_id` 与 `planned_quantity`；包含 part 行与 pending 行、两口径缺料、库存位置口径和其它计算信息 |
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
| `GET /boms/{id}`、`PATCH /boms/{id}` | BOM 容器与版本摘要；修改编号/名称；项目归档时不可修改，修改容器不改变已发布版本行 |
| `POST /boms/{id}/versions` | `{version, copy_from_version_id?}`；新建草稿版本，可从同 BOM 的已有版本复制行；版本号同 BOM 唯一 |
| `GET /bom-versions/{id}` | 版本详情：项目/BOM 信息、状态、发布/归档人、全部行、每行候选物料与发布快照 |
| `POST /bom-versions/{id}/items`、`PATCH/DELETE /bom-versions/{id}/items/{item_id}` | 仅草稿且项目活跃；字段含 `part_id/designators/quantity/quantity_scale/unit/raw_*/sort_order`；`part_id` 可为空；同版本位号不能重复；数量必须精确到其 scale 且 >0 |
| `POST /bom-versions/{id}/release` | 发布草稿并冻结；写入匹配物料身份/参数快照；无行或位号重复返回 422/409 |
| `POST /bom-versions/{id}/archive` | 归档草稿或已发布版本；已归档版本只读，重复归档 409 |
| `GET /bom-versions/{id}/shortage?planned_quantity=N` | 缺料分析；`N>=1`；返回两口径、库存位置、贡献行与 pending 行；不预留库存 |
| `POST /bom-versions/{id}/purchase-requests` | 由缺料生成采购需求；需要 `purchase.write`；body `{planned_quantity,basis,items?:[{part_id,quantity}],notes?}`；按来源/版本/计划/part 去重，冲突 409 |

匹配/数量规则：`internal_code` 精确匹配优先，其次制造商（规范化名称）+MPN 精确匹配；其余通过 `candidates` 人工确认。未匹配、单位不在现有 `UNIT_FAMILIES`、换算结果无法按目标物料 `quantity_scale` 精确表示或需求量溢出的行进入 `pending`，原因码包括 `unmatched_part`、`unit_incompatible`、`quantity_precision`、`quantity_overflow`。缺料需求 = 每台聚合数量 × 计划数量；实时/预计分别为 `max(0, 需求-可用)` 与 `max(0, 需求-可用-在途)`。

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

## 12. 尚未实现（后续版本）

- 外部物料 API Provider、API Token、API scope（V1.0.0）。
- 库存预留、低库存通知、国际化、主题（P3，待确认）。
- 采购收货的独立冲销/更正流程（当前通用冲销接口明确拒绝收货关联流水）。
- Docker/反向代理组合与生产恢复演练仍待目标环境验证；已有 Docker 配置不代表已验证容器构建。

采购不记录价格、金额、币种或成本；本 API 也不提供条码/二维码/标签打印。
