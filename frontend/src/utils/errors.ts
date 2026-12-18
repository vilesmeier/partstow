/** Translate API errors into concise Chinese messages with request ids. */

import { ApiError, isApiError } from '@/api/client'

const ERROR_MESSAGES: Record<string, string> = {
  network_error: '无法连接到服务器，请检查网络连接或稍后重试',
  invalid_credentials: '用户名或密码错误',
  csrf_failed: '请求安全校验失败，请刷新页面后重试',
  invalid_session: '登录已失效，请重新登录',
  unauthorized: '登录已失效，请重新登录',
  permission_denied: '没有执行该操作的权限',
  forbidden: '没有执行该操作的权限',
  validation_error: '输入内容校验失败，请检查填写项',
  too_many_requests: '操作过于频繁，请稍后再试',
  invalid_username: '用户名须为 3–64 位小写字母、数字、点、下划线或连字符',
  username_exists: '用户名已存在',
  invalid_password: '密码须至少 12 位，且不能与用户名相同',
  invalid_current_password: '当前密码不正确',
  invalid_display_name: '显示名称无效',
  cannot_disable_self: '不能停用当前登录的账号',
  invalid_role: '角色无效',
  user_not_found: '用户不存在',
  invalid_timezone: '时区无效，请填写合法的 IANA 时区名称',
  invalid_oidc_group_mapping: 'OIDC 组与角色映射无效',
  part_revision_conflict: '物料已被其他用户修改，请重新加载最新数据后再保存',
  part_archived: '物料已归档，请先恢复后再编辑',
  part_not_active: '物料未启用',
  part_not_archived: '物料未归档',
  part_not_found: '物料不存在',
  internal_code_exists: '内部编号已存在',
  category_not_found: '分类不存在',
  category_disabled: '分类已停用',
  category_cycle: '分类不能移动到自身或其子分类下',
  category_code_exists: '分类编码已存在',
  category_parent_disabled: '不能将分类移动到已停用的父分类下',
  category_has_active_children: '请先停用或移走启用中的子分类',
  category_has_active_parts: '分类下仍有启用的物料，不能停用该分类',
  location_not_found: '库位不存在',
  location_disabled: '库位已停用',
  location_cycle: '库位不能移动到自身或其子库位下',
  location_code_exists: '库位编码已存在',
  location_has_active_children: '请先停用启用中的子库位',
  location_parent_disabled: '不能将库位移动到已停用的父库位下',
  location_has_stock: '库位仍有库存，请先移出库存后再停用或更改可用性',
  manufacturer_not_found: '制造商不存在',
  supplier_not_found: '供应商不存在',
  required_parameters_missing: '缺少必填的动态参数',
  parameters_required_for_category_change: '更改分类时必须同时提交新分类的参数值',
  invalid_quantity: '数量格式无效',
  invalid_quantity_scale: '数量精度无效',
  invalid_min_stock: '最低库存无效',
  min_stock_required_for_unit_change: '更改计量单位时必须重新填写最低库存',
  invalid_parameter_value: '动态参数值无效',
  invalid_parameter_filter: '参数筛选条件无效',
  invalid_stock_status: '库存状态筛选值无效',
  invalid_sort: '排序字段无效',
  invalid_parameter_key: '参数键无效',
  invalid_parameter_definition: '参数定义无效',
  parameter_key_exists: '该分类已定义同名参数',
  parameter_override_incompatible: '参数覆盖与上级分类不兼容',
  parameter_definition_not_found: '参数定义不存在',
  bulk_edit_invalid: '批量编辑包含无法应用的条目，请先处理预览中的错误',
  duplicate_bulk_target: '同一物料不能重复出现在批量编辑中',
  stock_revision_conflict: '库存已发生变化，请核对最新结存后重新确认',
  stock_item_not_found: '库存结存不存在',
  insufficient_stock: '库存不足，无法完成操作',
  insufficient_stock_for_reversal: '剩余库存不足，无法冲销该流水',
  same_location: '源库位与目标库位不能相同',
  lot_not_found: '批次不存在',
  lot_archived: '批次已归档',
  lot_has_stock: '批次仍有库存，无法归档',
  movement_not_found: '库存流水不存在',
  movement_already_reversed: '该流水已经冲销',
  reversal_of_reversal_not_allowed: '冲销流水不能再次冲销',
  idempotency_conflict: '重复提交的内容与原请求不一致，请刷新后重试',
  idempotency_in_progress: '相同请求仍在处理中，请稍后重试',
  invalid_idempotency_key: '幂等键无效',
  invalid_location: '库位无效',
  invalid_quantity_unit: '计量单位无效',
  attachment_kind_required: '请选择上传文件或填写外部链接',
  attachment_kind_conflict: '文件与外部链接只能选择一种',
  attachment_not_found: '附件不存在',
  file_type_not_allowed: '文件类型不在允许范围内',
  invalid_title: '标题无效',
  invalid_url: '链接须为合法的 http(s) 地址',
  empty_file: '文件内容为空',
  invalid_filename: '文件名无效',
  payload_too_large: '上传文件超过大小限制',
  import_job_not_found: '导入任务不存在',
  import_job_not_committable: '只有已预览的导入任务可以提交',
  duplicate_import_file: '该期初库存文件已提交过，不能重复导入',
  no_import_rows_selected: '没有可提交的有效行',
  import_selection_invalid: '所选行中包含不可提交的记录',
  import_file_missing: '导入文件已不存在，请重新上传预览',
  invalid_field_mapping: '字段映射无效',
  missing_required_mapping: '必填字段尚未映射',
  invalid_import_options: '导入选项无效',
  invalid_import_type: '导入类型无效',
  unsupported_import_file: '仅支持 CSV 和 XLSX 文件',
  too_many_import_rows: '导入行数超过系统限制',
  empty_import_file: '导入文件为空',
  invalid_import_file: '无法解析导入文件',
  invalid_export_format: '导出格式无效',
  export_too_large: '导出数据量过大，无法生成单文件',
  export_filter_required: '导出缺少必要的筛选参数',
  part_has_stock_history: '物料已有库存流水，不能删除，请改为归档',
  part_has_purchase_history: '物料已有采购历史，不能删除，请改为归档',
  part_in_use: '物料仍被 BOM、采购、附件或替代关系引用，不能删除，请改为归档',
  supplier_part_in_use: '该供应商渠道已被采购订单引用，不能删除',
  alternative_part_not_found: '替代关系不存在',
  alternative_self_reference: '物料不能作为自身的替代物料',
  alternative_exists: '该替代物料已存在',
  project_not_found: '项目不存在',
  project_code_exists: '项目编号已存在',
  project_owner_unavailable: '所选项目负责人不可用',
  project_archived: '项目已归档，处于只读状态',
  project_not_archived: '项目尚未归档',
  project_already_archived: '项目已归档',
  invalid_project_code: '项目编号无效',
  bom_not_found: 'BOM 不存在',
  bom_code_exists: '同一项目下 BOM 编号已存在',
  invalid_bom_code: 'BOM 编号无效',
  bom_version_not_found: 'BOM 版本不存在',
  bom_version_exists: '该 BOM 版本号已存在',
  bom_version_mismatch: '复制来源必须是同一 BOM 的版本',
  bom_version_not_draft: '只有草稿版本可以执行该操作',
  bom_version_locked: 'BOM 版本已锁定，不能修改',
  bom_version_already_archived: 'BOM 版本已归档',
  bom_version_empty: 'BOM 版本至少需要一条明细才能发布',
  bom_version_id_required: 'BOM 导入需要选择目标草稿版本',
  bom_item_not_found: 'BOM 明细不存在',
  bom_item_identification_required: 'BOM 明细需要匹配物料或至少填写一个原始标识字段',
  duplicate_bom_designator: '位号重复或已在其他明细中使用',
  project_required_for_bom_version: 'BOM 版本必须属于一个项目',
  purchase_request_not_found: '采购申请不存在',
  purchase_request_not_open: '只有待处理的采购申请可以执行该操作',
  purchase_request_already_cancelled: '采购申请已取消',
  purchase_request_allocated: '已分配到采购订单的申请不能取消',
  purchase_request_exists: '该缺料来源、版本与计划数量已生成过采购申请',
  request_ids_required: '请至少选择一条采购申请',
  purchase_request_not_confirmed: '只有已确认的采购申请可以合并下单',
  part_not_in_shortage: '所选物料不在当前缺料结果中',
  no_current_shortage: '所选物料在当前基准下没有缺口',
  quantity_exceeds_shortage: '申请数量不能超过计算出的缺口数量',
  duplicate_purchase_request_part: '同一物料不能重复出现在转化结果中',
  purchase_order_not_found: '采购订单不存在',
  purchase_order_no_exists: '同一供应商下订单号已存在',
  purchase_order_not_draft: '只有草稿采购订单可以编辑或确认',
  purchase_order_not_cancellable: '只有未收货的草稿或已下单订单可以取消',
  purchase_order_has_receipts: '订单已有有效收货，不能取消，请使用部分关闭',
  purchase_order_not_receivable: '只有已下单或部分收货的订单可以收货',
  purchase_order_not_partially_received: '只有部分收货的订单可以关闭剩余数量',
  purchase_order_not_adjustable: '只有已下单或部分收货的订单可以调整数量',
  purchase_order_empty: '采购订单至少需要一条明细',
  purchase_order_has_allocations: '有来源分配的草稿订单不能直接替换明细',
  purchase_item_not_found: '采购订单明细不存在',
  supplier_not_active: '供应商已停用',
  supplier_part_not_found: '供应商渠道不存在',
  supplier_part_mismatch: '供应商渠道与所选供应商或物料不匹配',
  channel_selection_unknown_part: '所选渠道对应的物料不在本次订单中',
  duplicate_channel_selection: '同一物料的供应商渠道只能选择一次',
  duplicate_adjustment_item: '同一订单明细不能重复调整',
  quantity_below_committed: '新数量不能低于已收货与已取消数量之和',
  quantity_below_allocated: '新数量不能低于已分配给采购申请的数量',
  nothing_to_order: '当前可用库存、在途与所选申请下没有需要下单的数量',
  location_required: '合格或隔离入库需要选择库位',
  location_availability_mismatch: '收货处置与目标库位的可用性不一致（合格→正常库位，隔离→隔离库位）',
  lot_code_required: '合格或隔离入库需要填写批次号',
  over_receipt: '本次合格/隔离数量超过该明细的剩余待收数量',
  part_not_purchasable: '该物料状态不允许采购',
  actor_required: '缺少操作者信息',
  oidc_disabled: '系统未启用 OIDC 登录',
  not_ready: '服务尚未就绪',
  http_404: '请求的资源不存在',
  http_405: '请求方法不被允许',
  http_429: '操作过于频繁，请稍后再试',
  http_500: '服务器内部错误',
  http_502: '网关错误，请稍后重试',
  http_503: '服务暂时不可用，请稍后重试',
}

export function apiErrorMessage(error: unknown): string {
  if (isApiError(error)) {
    return ERROR_MESSAGES[error.code] ?? error.message ?? '操作失败，请稍后重试'
  }
  if (error instanceof Error && error.message) return error.message
  return '操作失败，请稍后重试'
}

export function apiErrorRequestId(error: unknown): string | null {
  return isApiError(error) ? error.requestId : null
}

export function apiErrorCode(error: unknown): string | null {
  return isApiError(error) ? error.code : null
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

/** Extra lines extracted from `details` (validation messages, missing fields, ...). */
export function apiErrorDetailLines(error: unknown, limit = 4): string[] {
  if (!isApiError(error)) return []
  const lines: string[] = []
  const details = error.details
  if (Array.isArray(details)) {
    for (const item of details) {
      const record = asRecord(item)
      if (!record) continue
      const location = Array.isArray(record.location)
        ? record.location.map(String).filter((part) => part !== 'body')
        : []
      const message = typeof record.message === 'string' ? record.message : ''
      if (!message) continue
      lines.push(location.length ? `${location.join('.')}: ${message}` : message)
      if (lines.length >= limit) break
    }
  } else {
    const record = asRecord(details)
    if (record) {
      const missing = record.missing
      if (Array.isArray(missing) && missing.length) {
        const labels = missing
          .map((item) => {
            const row = asRecord(item)
            return row && typeof row.label === 'string' ? row.label : null
          })
          .filter((label): label is string => Boolean(label))
        lines.push(`缺少必填参数：${labels.join('、') || `${missing.length} 项`}`)
      }
      const missingFields = record.missing_required_fields
      if (Array.isArray(missingFields) && missingFields.length) {
        lines.push(`缺少必填字段映射：${missingFields.map(String).join('、')}`)
      }
      if (typeof record.required_permission === 'string') {
        lines.push(`所需权限：${record.required_permission}`)
      }
      if (Array.isArray(record.invalid_rows) && record.invalid_rows.length) {
        lines.push(`${record.invalid_rows.length} 行无法提交`)
      }
    }
  }
  return lines.slice(0, limit)
}

/** True when the error is a stock revision conflict (for the adjust flow). */
export function isStockRevisionConflict(error: unknown): error is ApiError {
  return isApiError(error) && error.code === 'stock_revision_conflict'
}
