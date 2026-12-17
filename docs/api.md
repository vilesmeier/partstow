# PartStow — REST API

> 状态：V0.1.0 已实现。运行时 OpenAPI 位于 `GET /api/openapi.json`，Swagger UI 位于 `GET /api/docs`。本文只记录当前已交付资源；项目/BOM、采购与收货、外部物料 API、API Token 等后续版本接口不在本版本中。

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
- 物料编辑必须提交当前 `revision`；库存写入建议/可携带 `Idempotency-Key` 头。同键同请求重放原结果，同键不同请求返回 `409 idempotency_conflict`。幂等记录与库存事务同提交。
- 状态冲突、版本冲突、重复唯一键等返回 `409`；输入校验失败返回 `422`；未登录 `401`；无权限 `403`；不存在 `404`；上传过大 `413`；登录失败过多次 `429`。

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
| `GET /parts` | 物料列表/搜索；筛选：`q`、分类（含后代）、制造商、标签、封装、状态、库位（含后代）、库存状态、参数范围 |
| `GET /parts/duplicate-candidates?manufacturer_id=&mpn=` | 返回同制造商+规范化 MPN 的候选物料，不自动合并 |
| `GET /parts/{id}` | 详情：参数定义当前值、供应商渠道、重复候选、库存汇总；不返回附件二进制 |
| `POST /parts` | 创建；`internal_code` 省略时自动分配 `P-000001` 形式编号；必填参数必需；分类/制造商必须启用 |
| `PATCH /parts/{id}` | 提交 `revision`；支持字段修改、标签/参数替换；改变分类时必须同时提交完整 `parameters` |
| `POST /parts/{id}/archive`、`POST /parts/{id}/unarchive` | 需要 `{revision}`；归档后只读；恢复为停用状态 |
| `DELETE /parts/{id}` | 仅当无库存批次、供应商渠道、附件引用时可硬删除，否则 409 |
| `POST /parts/{id}/supplier-parts` | 关联供应商 SKU/链接/观察时间；同供应商 SKU 查重 |
| `GET/PATCH/DELETE /parts/{id}/supplier-parts/{sid}` | 查看/修改/删除渠道；删除渠道不删除物料 |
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
| `GET /movements`、`GET /movements/{id}` | 流水查询；支持物料、批次、库位、操作者、类型、group、时间范围、分页/排序 |
| `POST /inventory/receive` | 手工入库；可复用/新建批次，创建/增加结存，写 `receive` 流水 |
| `POST /inventory/issue` | 指定结存出库；原子条件扣减，库存不足 409 |
| `POST /inventory/transfer` | 同批次从源库位移到目标库位；同事务生成 `transfer_out` 和 `transfer_in`，group_id 关联；总量不变 |
| `POST /inventory/adjust` | 盘点/调整；提交 `stock_item_id`、`counted_quantity` 和当前 `expected_revision`；版本变化返回 409 并给出当前数量/revision |
| `POST /inventory/reverse` | 冲销一组流水；引用原流水、拒绝重复冲销或冲销冲销；任一反向库存不足则事务回滚 |

`POST /inventory/*` 都接受可选 `Idempotency-Key` 头；前端应始终生成并在同一次提交重试时复用。库存操作响应包含更新后的结存对象、流水（移库两条）以及各自 revision。`quarantine` 库位结存计入实物总量、不计入可用量。

`GET /parts/{id}` 与列表中的 `available_stock` 仅汇总 `availability=normal` 的库位；`physical_stock` 汇总全部库位。`min_stock` 与可用量比较得出 `out_of_stock` / `low_stock` / `in_stock`。

## 7. 附件

| 方法/路径 | 说明 |
|---|---|
| `GET /parts/{id}/attachments` | 列出物料附件/外链 |
| `POST /parts/{id}/attachments` | `multipart/form-data`：上传文件（`file`，可带 `title/doc_type/note`）或创建外链（`title` + `url` + 可选元数据），二选一 |
| `DELETE /parts/{id}/attachments/{attachment_id}` | 解除关联并在无其他引用时删除存储；文件删除在数据库提交后执行 |
| `GET /attachments/{attachment_id}/download` | 受登录保护的本地文件下载；外链无此下载，返回 404 |

文件校验扩展名白名单与 `PARTSTOW_UPLOAD_MAX_SIZE`，随机存储键，保存 SHA-256、大小、MIME、上传者和时间。外链仅接受 http/https，不自动抓取。当前版本所有文件以下载形式返回，不提供 PDF/图片内嵌预览。

## 8. 导入与导出

### 导入

| 方法/路径 | 说明 |
|---|---|
| `POST /imports/preview` | `multipart/form-data`：`import_type`（`parts`/`opening_stock`）、`file`、可选 `options` JSON。保存文件、生成预览并记录 ImportJob；只读业务数据 |
| `GET /imports`、`GET /imports/{id}` | 导入任务记录、策略、文件摘要、预览/提交结果 |
| `POST /imports/{id}/commit` | `{selected_rows?: [行号...]}`；重新校验后提交选中有效行；同一 job 重复提交返回原结果，不重复入库 |

`options` 字段：

```json
{
  "field_mapping": {"源列名": "目标字段", "Vds": "param:vds"},
  "mode": "create",
  "match_field": "internal_code",
  "update_fields": ["name", "package"]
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
- 导入在进程内同步执行；无 Redis/消息队列。文件保存在数据目录的 `imports/temporary/`。

### 导出

| 方法/路径 | 说明 |
|---|---|
| `GET /exports/parts` | 物料导出；过滤参数与 `/parts` 一致（`q/category_id/manufacturer_id/tag/package/status/location_id/stock_status/parameter_filters`） |
| `GET /exports/stock` | 结存导出；过滤参数与 `/stock` 一致 |
| `GET /exports/movements` | 流水导出；过滤参数与 `/movements` 一致（`type` 为筛选别名） |
| 通用查询参数 | `format=csv`（默认）或 `format=xlsx` |

导出保留基础单位、标度、参数值与单位；物料导出含动态参数 JSON 列。CSV 使用 UTF-8 BOM，XLSX 使用标准工作簿。导出不等同于数据库+附件的完整备份；完整备份请使用 `partstow backup`。

## 9. 搜索与仪表盘

| 方法/路径 | 说明 |
|---|---|
| `GET /search?q=&limit=` | 物料内部编号/名称/MPN/标签检索，分页返回物料摘要 |
| `GET /dashboard` | 物料/分类/库位数量、按单位分组库存、低库存、缺货、最近流水；不混加不同单位 |

## 10. 尚未实现（后续版本）

- 项目、BOM、缺料分析、项目领用（V0.2.0）。
- 采购需求、订单、分批收货、关闭未收部分（V0.2.0）。
- 替代物料、附件安全预览、BOM/采购/缺料导出（V0.2.0）。
- 外部物料 API Provider、API Token、API scope（V1.0.0）。
- 库存预留、低库存通知、国际化、主题（P3，待确认）。

采购不记录价格、金额、币种或成本；本 API 也不提供条码/二维码/标签打印。
