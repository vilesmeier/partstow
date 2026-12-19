import { describe, expect, it } from 'vitest'

import type {
  PurchaseOrderDetail,
  ShortagePartView,
  ShortageView,
} from '@/api/types'
import {
  compareDecimalStrings,
  isPositiveDecimal,
  parseBomImportRowData,
  purchaseOrderCanCancel,
  purchaseOrderHasReceivedQuantity,
  purchaseOrderIsReceivable,
  shortageConversionCandidates,
  validateShortageConversionRows,
} from '../workflow'

function shortagePart(overrides: Partial<ShortagePartView> = {}): ShortagePartView {
  return {
    part_id: 'part-1',
    internal_code: 'P-001',
    name: 'Capacitor',
    manufacturer_name: 'ACME',
    mpn: 'CAP-10U',
    package: '0603',
    base_unit: 'pcs',
    quantity_scale: 0,
    per_unit_quantity: '2',
    requirement: '16',
    physical_stock: '12',
    available_stock: '10',
    in_transit: '6',
    realtime_shortage: '6',
    projected_shortage: '0',
    stock_locations: [],
    stock_lots: [],
    bom_item_ids: ['item-1'],
    designators: ['C1'],
    sources: [],
    ...overrides,
  }
}

function shortage(parts: ShortagePartView[]): ShortageView {
  return {
    bom_version_id: 'version-1',
    bom_id: 'bom-1',
    project_id: 'project-1',
    project_code: 'PRJ-1',
    project_name: 'Project',
    bom_code: 'BOM-1',
    bom_name: 'Main',
    version: 'V1',
    state: 'released',
    planned_quantity: 8,
    calculated_at: '2026-12-18T00:00:00Z',
    is_multi_level: false,
    ready_now: false,
    ready_projected: true,
    parts,
    pending: [],
    excluded: [],
  }
}

function order(state: PurchaseOrderDetail['state'], received: string): PurchaseOrderDetail {
  return {
    id: 'order-1',
    supplier_id: 'supplier-1',
    supplier_name: 'Supplier',
    order_no: 'PO-1',
    state,
    ordered_at: null,
    closed_at: null,
    cancelled_at: null,
    notes: null,
    item_count: 1,
    created_at: '2026-12-18T00:00:00Z',
    updated_at: '2026-12-18T00:00:00Z',
    items: [
      {
        id: 'item-1',
        part_id: 'part-1',
        part_internal_code: 'P-001',
        part_name: 'Capacitor',
        part_manufacturer_name: null,
        part_mpn: null,
        part_package: null,
        part_base_unit: 'pcs',
        part_quantity_scale: 0,
        supplier_part_id: null,
        supplier_sku: null,
        url: null,
        qty_ordered: '10',
        qty_received: received,
        qty_cancelled: '0',
        qty_pending: '10',
        sort_order: 0,
        allocations: [],
        created_at: '2026-12-18T00:00:00Z',
        updated_at: '2026-12-18T00:00:00Z',
      },
    ],
    receipts: [],
  }
}

describe('compareDecimalStrings', () => {
  it('compares plain decimal strings without floating point', () => {
    expect(compareDecimalStrings('10', '2')).toBe(1)
    expect(compareDecimalStrings('2', '10')).toBe(-1)
    expect(compareDecimalStrings('1.5', '1.50')).toBe(0)
    expect(compareDecimalStrings('0.001', '0')).toBe(1)
    expect(compareDecimalStrings('-1', '0')).toBe(-1)
    expect(compareDecimalStrings('-2.5', '-2.50')).toBe(0)
  })

  it('rejects values that are not plain decimals', () => {
    expect(compareDecimalStrings('', '1')).toBeNull()
    expect(compareDecimalStrings('1e3', '1000')).toBeNull()
    expect(compareDecimalStrings('1,000', '1000')).toBeNull()
    expect(compareDecimalStrings('NaN', '0')).toBeNull()
  })

  it('detects positive decimals', () => {
    expect(isPositiveDecimal('0.0001')).toBe(true)
    expect(isPositiveDecimal('0')).toBe(false)
    expect(isPositiveDecimal('-1')).toBe(false)
    expect(isPositiveDecimal('abc')).toBe(false)
  })
})

describe('shortage conversion helpers', () => {
  it('returns only parts with a positive shortage for the chosen basis', () => {
    const view = shortage([
      shortagePart(),
      shortagePart({
        part_id: 'part-2',
        internal_code: 'P-002',
        realtime_shortage: '0',
        projected_shortage: '3',
      }),
    ])
    expect(shortageConversionCandidates(view, 'realtime').map((row) => row.part_id)).toEqual([
      'part-1',
    ])
    expect(shortageConversionCandidates(view, 'projected').map((row) => row.part_id)).toEqual([
      'part-2',
    ])
  })

  it('validates quantity bounds against the selected basis', () => {
    const view = shortage([shortagePart(), shortagePart({ part_id: 'part-2', internal_code: 'P-002' })])
    expect(
      validateShortageConversionRows(
        [
          { part_id: 'part-1', quantity: '6' },
          { part_id: 'part-2', quantity: '0.5' },
        ],
        view,
        'realtime',
      ),
    ).toEqual([])

    const errors = validateShortageConversionRows(
      [
        { part_id: 'part-1', quantity: '6.01' },
        { part_id: 'part-1', quantity: '1' },
        { part_id: 'part-2', quantity: '0' },
        { part_id: 'missing', quantity: '1' },
      ],
      view,
      'realtime',
    )
    expect(errors).toHaveLength(4)
    expect(errors[0]).toContain('不能超过缺口')
    expect(errors[1]).toContain('重复')
    expect(errors[2]).toContain('大于 0')
    expect(errors[3]).toContain('没有缺口')
  })

  it('rejects parts without a shortage under the projected basis', () => {
    const view = shortage([shortagePart()])
    const errors = validateShortageConversionRows(
      [{ part_id: 'part-1', quantity: '1' }],
      view,
      'projected',
    )
    expect(errors).toEqual(['物料 part-1 在当前基准下没有缺口'])
  })
})

describe('parseBomImportRowData', () => {
  it('extracts structured BOM row data and candidates', () => {
    const parsed = parseBomImportRowData({
      part_id: null,
      designators: 'C1 C2',
      quantity: '2',
      quantity_scale: 0,
      unit: 'pcs',
      raw_internal_code: 'CAP-1',
      raw_mpn: '10uF',
      raw_manufacturer: 'ACME',
      raw_name: 'Cap',
      raw_package: '0603',
      raw_description: 'Ceramic capacitor',
      raw_supplier: 'DigiKey',
      raw_supplier_sku: 'CAP-CLICK',
      note: 'preferred',
      source: 'Altium',
      line_no: 7,
      enabled: false,
      existing_item_id: 'item-1',
      changed_fields: ['quantity', 'enabled'],
      changed: true,
      candidates: [
        {
          part_id: 'part-9',
          internal_code: 'P-009',
          name: 'Capacitor 10uF',
          manufacturer_name: 'ACME',
          mpn: 'CAP-10U',
          package: '0603',
          base_unit: 'pcs',
          status: 'active',
          extra: 'ignored',
        },
        { invalid: true },
      ],
    })
    expect(parsed).not.toBeNull()
    expect(parsed?.designators).toBe('C1 C2')
    expect(parsed?.quantity).toBe('2')
    expect(parsed?.candidates).toHaveLength(1)
    expect(parsed?.candidates[0]?.internal_code).toBe('P-009')
    expect(parsed?.raw_mpn).toBe('10uF')
    expect(parsed?.raw_description).toBe('Ceramic capacitor')
    expect(parsed?.raw_supplier_sku).toBe('CAP-CLICK')
    expect(parsed?.line_no).toBe(7)
    expect(parsed?.enabled).toBe(false)
    expect(parsed?.existing_item_id).toBe('item-1')
    expect(parsed?.changed_fields).toEqual(['quantity', 'enabled'])
    expect(parsed?.changed).toBe(true)
  })

  it('returns null for non-object data', () => {
    expect(parseBomImportRowData(null)).toBeNull()
    expect(parseBomImportRowData([])).toBeNull()
    expect(parseBomImportRowData('text')).toBeNull()
  })
})

describe('purchase order rules', () => {
  it('detects received quantities and cancellation eligibility', () => {
    expect(purchaseOrderHasReceivedQuantity(order('ordered', '0'))).toBe(false)
    expect(purchaseOrderHasReceivedQuantity(order('partially_received', '0.5'))).toBe(true)
    expect(purchaseOrderCanCancel(order('draft', '0'))).toBe(true)
    expect(purchaseOrderCanCancel(order('ordered', '0'))).toBe(true)
    expect(purchaseOrderCanCancel(order('ordered', '1'))).toBe(false)
    expect(purchaseOrderCanCancel(order('partially_received', '1'))).toBe(false)
    expect(purchaseOrderCanCancel(order('received', '10'))).toBe(false)
    expect(purchaseOrderCanCancel(order('cancelled', '0'))).toBe(false)
  })

  it('recognizes receivable states', () => {
    expect(purchaseOrderIsReceivable('ordered')).toBe(true)
    expect(purchaseOrderIsReceivable('partially_received')).toBe(true)
    expect(purchaseOrderIsReceivable('draft')).toBe(false)
    expect(purchaseOrderIsReceivable('received')).toBe(false)
    expect(purchaseOrderIsReceivable('closed_partial')).toBe(false)
  })
})
