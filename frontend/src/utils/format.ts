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
    }[code] ?? code
  )
}
