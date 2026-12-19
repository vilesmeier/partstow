/** Pure helpers for the V0.2.0 workflow UI (shortage conversion, BOM import rows, order rules). */

import type {
  BomImportCandidateView,
  PurchaseOrderDetail,
  PurchaseOrderItemView,
  ShortageBasis,
  ShortageView,
} from '@/api/types'

const DECIMAL_PATTERN = /^[+-]?\d+(?:\.\d+)?$/

interface ParsedDecimal {
  negative: boolean
  integer: string
  fraction: string
}

function parseDecimal(value: string): ParsedDecimal | null {
  const text = value.trim()
  if (!DECIMAL_PATTERN.test(text)) return null
  let negative = false
  let digits = text
  if (digits.startsWith('+') || digits.startsWith('-')) {
    negative = digits.startsWith('-')
    digits = digits.slice(1)
  }
  const [integer, fraction = ''] = digits.split('.')
  const normalizedInteger = integer.replace(/^0+(?=\d)/, '') || '0'
  const normalizedFraction = fraction.replace(/0+$/, '')
  return {
    negative: negative && !(normalizedInteger === '0' && normalizedFraction === ''),
    integer: normalizedInteger,
    fraction: normalizedFraction,
  }
}

/**
 * Compares two decimal strings without using binary floating point.
 * Returns -1, 0 or 1; returns null when either value is not a plain decimal.
 */
export function compareDecimalStrings(left: string, right: string): number | null {
  const a = parseDecimal(left)
  const b = parseDecimal(right)
  if (!a || !b) return null
  if (a.negative !== b.negative) return a.negative ? -1 : 1
  const sign = a.negative ? -1 : 1
  if (a.integer.length !== b.integer.length) {
    return a.integer.length > b.integer.length ? sign : -sign
  }
  if (a.integer !== b.integer) return a.integer > b.integer ? sign : -sign
  const width = Math.max(a.fraction.length, b.fraction.length)
  const fractionA = a.fraction.padEnd(width, '0')
  const fractionB = b.fraction.padEnd(width, '0')
  if (fractionA === fractionB) return 0
  return fractionA > fractionB ? sign : -sign
}

export function isPositiveDecimal(value: string): boolean {
  const compared = compareDecimalStrings(value, '0')
  return compared !== null && compared > 0
}

export interface ShortageConversionRow {
  part_id: string
  internal_code: string
  name: string
  base_unit: string
  available_stock: string
  in_transit: string
  quantity: string
}

/** Matched parts that have a positive shortage under the chosen basis. */
export function shortageConversionCandidates(
  shortage: ShortageView,
  basis: ShortageBasis,
): ShortageConversionRow[] {
  return shortage.parts
    .map((part) => {
      const quantity = basis === 'realtime' ? part.realtime_shortage : part.projected_shortage
      return {
        part_id: part.part_id,
        internal_code: part.internal_code,
        name: part.name,
        base_unit: part.base_unit,
        available_stock: part.available_stock,
        in_transit: part.in_transit,
        quantity,
      }
    })
    .filter((row) => isPositiveDecimal(row.quantity))
}

/** Returns row-level error messages for quantities that cannot be submitted. */
export function validateShortageConversionRows(
  rows: { part_id: string; quantity: string }[],
  shortage: ShortageView,
  basis: ShortageBasis,
): string[] {
  const errors: string[] = []
  const candidates = new Map(
    shortageConversionCandidates(shortage, basis).map((row) => [row.part_id, row]),
  )
  const seen = new Set<string>()
  for (const row of rows) {
    const candidate = candidates.get(row.part_id)
    if (!candidate) {
      errors.push(`物料 ${row.part_id} 在当前基准下没有缺口`)
      continue
    }
    if (seen.has(row.part_id)) {
      errors.push(`物料 ${candidate.internal_code} 重复提交`)
      continue
    }
    seen.add(row.part_id)
    const quantity = row.quantity.trim()
    const compared = compareDecimalStrings(quantity, '0')
    if (compared === null) {
      errors.push(`物料 ${candidate.internal_code} 的申请数量不是合法数字`)
      continue
    }
    if (compared <= 0) {
      errors.push(`物料 ${candidate.internal_code} 的申请数量必须大于 0`)
      continue
    }
    const max = compareDecimalStrings(quantity, candidate.quantity)
    if (max === null || max > 0) {
      errors.push(
        `物料 ${candidate.internal_code} 的申请数量不能超过缺口 ${candidate.quantity} ${candidate.base_unit}`,
      )
    }
  }
  return errors
}

export interface BomImportRowData {
  part_id: string | null
  designators: string | null
  quantity: string | null
  quantity_scale: number | null
  unit: string | null
  raw_internal_code: string | null
  raw_manufacturer: string | null
  raw_mpn: string | null
  raw_name: string | null
  raw_package: string | null
  raw_description: string | null
  raw_supplier: string | null
  raw_supplier_sku: string | null
  note: string | null
  source: string | null
  line_no: number | null
  dnp: boolean
  enabled: boolean
  existing_item_id: string | null
  changed_fields: string[]
  changed: boolean
  candidates: BomImportCandidateView[]
}

function optionalString(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null
}

function optionalNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function parseCandidate(value: unknown): BomImportCandidateView | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const record = value as Record<string, unknown>
  if (typeof record.part_id !== 'string' || typeof record.internal_code !== 'string') return null
  return {
    part_id: record.part_id,
    internal_code: record.internal_code,
    name: typeof record.name === 'string' ? record.name : '',
    manufacturer_name: optionalString(record.manufacturer_name),
    mpn: optionalString(record.mpn),
    package: optionalString(record.package),
    base_unit: typeof record.base_unit === 'string' ? record.base_unit : '',
    status: typeof record.status === 'string' ? record.status : '',
  }
}

/** Safely reads a BOM import preview row's `data` payload, including candidates. */
export function parseBomImportRowData(data: unknown): BomImportRowData | null {
  if (!data || typeof data !== 'object' || Array.isArray(data)) return null
  const record = data as Record<string, unknown>
  const candidates = Array.isArray(record.candidates)
    ? record.candidates
        .map(parseCandidate)
        .filter((candidate): candidate is BomImportCandidateView => candidate !== null)
    : []
  return {
    part_id: optionalString(record.part_id),
    designators: optionalString(record.designators),
    quantity: optionalString(record.quantity),
    quantity_scale: optionalNumber(record.quantity_scale),
    unit: optionalString(record.unit),
    raw_internal_code: optionalString(record.raw_internal_code),
    raw_manufacturer: optionalString(record.raw_manufacturer),
    raw_mpn: optionalString(record.raw_mpn),
    raw_name: optionalString(record.raw_name),
    raw_package: optionalString(record.raw_package),
    raw_description: optionalString(record.raw_description),
    raw_supplier: optionalString(record.raw_supplier),
    raw_supplier_sku: optionalString(record.raw_supplier_sku),
    note: optionalString(record.note),
    source: optionalString(record.source),
    line_no: optionalNumber(record.line_no),
    dnp: record.dnp === true,
    enabled: record.enabled !== false,
    existing_item_id: optionalString(record.existing_item_id),
    changed_fields: Array.isArray(record.changed_fields)
      ? record.changed_fields.filter((field): field is string => typeof field === 'string')
      : [],
    changed: record.changed === true,
    candidates,
  }
}

export function purchaseOrderHasReceivedQuantity(
  order: Pick<PurchaseOrderDetail, 'items'>,
): boolean {
  return order.items.some((item: PurchaseOrderItemView) => isPositiveDecimal(item.qty_received))
}

/** Cancel is only valid for draft/ordered orders without any effective receipt. */
export function purchaseOrderCanCancel(
  order: Pick<PurchaseOrderDetail, 'state' | 'items'>,
): boolean {
  return (
    (order.state === 'draft' || order.state === 'ordered') &&
    !purchaseOrderHasReceivedQuantity(order)
  )
}

export function purchaseOrderIsReceivable(state: string): boolean {
  return state === 'ordered' || state === 'partially_received'
}
