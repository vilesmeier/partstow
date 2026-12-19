/** Display-only formatting helpers. Quantity formatting never uses JS floats. */

let displayTimezone: string | undefined

export function setDisplayTimezone(timezone: string | null | undefined): void {
  displayTimezone = timezone || undefined
}

export function getDisplayTimezone(): string | undefined {
  return displayTimezone
}

/** Add thousands separators to a decimal string while preserving all digits. */
export function groupDecimal(value: string): string {
  const text = value.trim()
  if (!text) return '—'
  const match = /^([+-]?)(\d+)(\.\d+)?$/.exec(text)
  if (!match) return text
  const sign = match[1] ?? ''
  const integer = match[2] ?? '0'
  const fraction = match[3] ?? ''
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${sign}${grouped}${fraction}`
}

export function formatQuantity(value: string | null | undefined, unit?: string | null): string {
  if (value === null || value === undefined || value === '') return '—'
  const grouped = groupDecimal(value)
  return unit ? `${grouped} ${unit}` : grouped
}

interface DateTimeParts {
  year: string
  month: string
  day: string
  hour: string
  minute: string
  second: string
}

function dateTimeParts(date: Date, timezone?: string): DateTimeParts | null {
  try {
    const formatter = new Intl.DateTimeFormat('en-CA', {
      timeZone: timezone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23',
    })
    const parts: Record<string, string> = {}
    for (const part of formatter.formatToParts(date)) {
      if (part.type !== 'literal') parts[part.type] = part.value
    }
    return {
      year: parts.year ?? '',
      month: parts.month ?? '',
      day: parts.day ?? '',
      hour: parts.hour ?? '',
      minute: parts.minute ?? '',
      second: parts.second ?? '',
    }
  } catch {
    return null
  }
}

/** Deterministic "YYYY-MM-DD HH:mm" in the configured display timezone. */
export function formatDateTime(
  value: string | number | null | undefined,
  options: { timezone?: string; seconds?: boolean } = {},
): string {
  if (value === null || value === undefined || value === '') return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  const parts = dateTimeParts(date, options.timezone ?? displayTimezone) ?? dateTimeParts(date)
  if (!parts) return date.toISOString()
  const time = options.seconds
    ? `${parts.hour}:${parts.minute}:${parts.second}`
    : `${parts.hour}:${parts.minute}`
  return `${parts.year}-${parts.month}-${parts.day} ${time}`
}

/** Deterministic "YYYY-MM-DD" in the configured display timezone. */
export function formatDate(
  value: string | number | null | undefined,
  options: { timezone?: string } = {},
): string {
  if (value === null || value === undefined || value === '') return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  const parts = dateTimeParts(date, options.timezone ?? displayTimezone) ?? dateTimeParts(date)
  if (!parts) return date.toISOString().slice(0, 10)
  return `${parts.year}-${parts.month}-${parts.day}`
}

export function formatFileSize(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

/** ISO instant for API datetime fields from a date picker timestamp. */
export function isoFromMs(ms: number | null | undefined): string | null {
  if (ms === null || ms === undefined) return null
  return new Date(ms).toISOString()
}

/** "YYYY-MM-DD" (local calendar day) for date-only API fields. */
export function dateStringFromMs(ms: number | null | undefined): string | null {
  if (ms === null || ms === undefined) return null
  const date = new Date(ms)
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

/** Timestamp for a date picker from an ISO datetime/date string. */
export function msFromIso(value: string | null | undefined): number | null {
  if (!value) return null
  const parsed = new Date(value).getTime()
  return Number.isNaN(parsed) ? null : parsed
}

export type TagType = 'default' | 'success' | 'warning' | 'error' | 'info'

export const ROLE_LABELS: Record<string, string> = {
  Admin: '管理员',
  Editor: '编辑者',
  Operator: '操作员',
  Viewer: '只读成员',
}

export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role
}

export function parameterTypeLabel(type: string): string {
  return { text: '文本', number: '数值', boolean: '布尔', enum: '枚举' }[type] ?? type
}

export function movementTypeLabel(type: string): string {
  return (
    {
      receive: '入库',
      issue: '出库',
      transfer_out: '移库转出',
      transfer_in: '移库转入',
      adjustment: '盘点调整',
      reversal: '冲销',
    }[type] ?? type
  )
}

const MOVEMENT_TAG_TYPES: Record<string, TagType> = {
  receive: 'success',
  issue: 'warning',
  transfer_out: 'info',
  transfer_in: 'info',
  adjustment: 'warning',
  reversal: 'error',
}

export function movementTypeTagType(type: string): TagType {
  return MOVEMENT_TAG_TYPES[type] ?? 'default'
}

export function projectStatusLabel(status: string): string {
  return { active: '进行中', archived: '已归档' }[status] ?? status
}

export function bomVersionStateLabel(state: string): string {
  return { draft: '草稿', released: '已发布', archived: '已归档' }[state] ?? state
}

export function shortageBasisLabel(basis: string | null | undefined): string {
  return { realtime: '实时缺口（仅扣减可用库存）', projected: '预计缺口（再扣减在途）' }[
    basis ?? ''
  ] ?? (basis || '—')
}

export function purchaseSourceLabel(source: string): string {
  return { manual: '手工', shortage: '缺料', low_stock: '低库存' }[source] ?? source
}

export function purchaseRequestStateLabel(state: string): string {
  return { open: '待处理', confirmed: '已确认', cancelled: '已取消' }[state] ?? state
}

export function purchaseOrderStateLabel(state: string): string {
  return (
    {
      draft: '草稿',
      ordered: '已下单',
      partially_received: '部分收货',
      received: '已收货',
      cancelled: '已取消',
      closed_partial: '部分关闭',
    }[state] ?? state
  )
}

export function receiptDispositionLabel(disposition: string): string {
  return { qualified: '合格入库', quarantine: '隔离入库', rejected: '拒收' }[disposition] ?? disposition
}

export function shortagePendingReasonLabel(reason: string): string {
  return (
    {
      unmatched_part: '未匹配物料',
      unit_incompatible: '单位不兼容',
      quantity_precision: '数量精度无法表示',
      quantity_overflow: '数量超出精度上限',
      child_bom_version_not_locked: '子 BOM 版本未锁定（须已发布或归档）',
      child_bom_version_missing: '子 BOM 版本不存在',
      child_bom_cycle: '子 BOM 循环引用',
      subassembly_cycle: '子 BOM 循环引用',
      subassembly_depth_exceeded: '子 BOM 层级超过上限',
      child_bom_unit_invalid: '子 BOM 计量单位须为计数单位',
      bom_item_part_and_child_conflict: '同一行不能同时引用物料和子 BOM',
      dnp: 'DNP（不贴片）',
      disabled: '已停用',
      expansion_node_limit_exceeded: '展开节点超过限制',
      expansion_time_limit_exceeded: '展开计算超过时间限制',
    }[reason] ?? reason
  )
}

export function bomTypeLabel(value: string): string {
  return (
    {
      pcb: 'PCB',
      board: '单板',
      module: '模块',
      system: '整机',
      generic: '通用',
    }[value] ?? value
  )
}

export function bomStatusLabel(value: string): string {
  return { active: '启用', archived: '已归档' }[value] ?? value
}

export function designatorCountLabel(count: number): string {
  return `${count} 个位号`
}

export function bomDiffFieldLabel(field: string): string {
  return (
    {
      part_id: '匹配物料',
      child_bom_version_id: '子 BOM 版本',
      quantity: '数量',
      unit: '单位',
      dnp: 'DNP',
      enabled: '启用状态',
      designators: '位号',
      raw_internal_code: '原始内部编号',
      raw_manufacturer: '原始制造商',
      raw_mpn: '原始型号',
      raw_name: '原始名称',
      raw_package: '原始封装',
      raw_description: '原始描述',
      raw_supplier: '原始供应商',
      raw_supplier_sku: '原始供应商料号',
      note: '备注',
      source: '数据来源',
      line_no: '源行号',
      part: '匹配物料',
    }[field] ?? field
  )
}

export function bomDiffChangeLabel(change: string): string {
  return { added: '新增', removed: '删除', changed: '变更' }[change] ?? change
}

export function lowStockSkipReasonLabel(reason: string): string {
  return (
    {
      part_not_found: '物料不存在',
      part_not_active: '物料未启用',
      min_stock_not_set: '未设置最低库存',
      not_low_stock: '可用库存未低于最低库存',
      existing_request: '已存在相同低库存申请',
    }[reason] ?? reason
  )
}

export function importIssueLabel(code: string): string {
  return (
    {
      duplicate_row: '文件内存在重复行',
      duplicate_candidate: '存在重复候选物料',
      duplicate_import_file: '相同文件已提交过',
      name_required: '缺少名称',
      category_code_required: '缺少分类编码',
      category_code_invalid: '分类编码无效',
      category_not_found: '分类不存在',
      category_disabled: '分类已停用',
      manufacturer_not_found: '制造商不存在',
      manufacturer_disabled: '制造商已停用',
      base_unit_required: '缺少计量单位',
      base_unit_invalid: '计量单位无效',
      quantity_required: '缺少数量',
      quantity_invalid: '数量无效',
      quantity_not_validated: '数量未通过校验',
      quantity_scale_invalid: '数量精度无效',
      min_stock_invalid: '最低库存无效',
      status_invalid: '状态无效',
      internal_code_required: '缺少内部编号',
      internal_code_invalid: '内部编号无效',
      internal_code_exists: '内部编号已存在',
      location_code_required: '缺少库位编码',
      location_code_invalid: '库位编码无效',
      location_not_found: '库位不存在',
      location_disabled: '库位已停用',
      lot_code_required: '缺少批次号',
      part_not_found: '物料不存在',
      part_archived: '物料已归档',
      part_not_active: '物料未启用',
      ambiguous_part_match: '匹配到多个物料',
      match_fields_required: '缺少匹配字段',
      date_invalid: '日期格式无效',
      expiry_before_mfg: '有效期早于生产日期',
      required_parameter_values_not_imported: '必填参数未随导入提供',
      unit_invalid: '计量单位无效',
      designators_too_long: '位号过长',
      internal_code_too_long: '内部编号过长',
      mpn_too_long: '型号过长',
      manufacturer_too_long: '制造商过长',
      name_too_long: '名称过长',
      package_too_long: '封装过长',
      bom_item_identification_required: 'BOM 行需要匹配物料或至少一个原始标识字段',
      duplicate_bom_designator: '位号重复',
      internal_code_not_found: '内部编号未找到对应物料',
      ambiguous_manufacturer_mpn: '制造商 + 型号匹配到多个物料',
      manufacturer_required: '仅有型号时缺少制造商',
      candidate_selection_required: '存在候选物料，需人工确认',
      no_part_match: '未匹配到物料',
      unit_incompatible: 'BOM 单位与物料单位不兼容',
      unit_conversion_required: 'BOM 单位与物料单位不同，需要换算',
      package_mismatch: '封装与匹配物料不一致，需人工确认',
      supplier_not_found: '供应商不存在',
      supplier_sku_not_found: '未找到该供应商料号',
      supplier_sku_ambiguous: '供应商料号匹配到多个物料',
      ambiguous_supplier_sku: '供应商料号匹配到多条渠道，需人工确认',
      supplier_sku_conflict: '供应商料号与行内其他标识冲突',
      ambiguous_existing_match: 'BOM 现有明细匹配到多行，无法自动更新',
      duplicate_import_match: '同一现有明细被多行重复匹配',
      line_no_invalid: '源行号无效',
      enabled_invalid: '启用状态值无效',
      bom_version_conflict: 'BOM 版本已在预览后被修改，请重新预览',
      sheet_not_found: '工作表不存在',
      import_template_not_found: '导入模板不存在',
      invalid_field_mapping: '字段映射无效',
      invalid_import_options: '导入选项无效',
      bom_import_row_invalid: 'BOM 导入行已失效，请重新预览',
      bom_import_subassembly_row: '子 BOM 行不能通过 BOM 导入更新',
    }[code] ?? code
  )
}
