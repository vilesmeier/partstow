import { afterEach, describe, expect, it } from 'vitest'

import {
  dateStringFromMs,
  formatDate,
  formatDateTime,
  formatFileSize,
  formatQuantity,
  groupDecimal,
  importIssueLabel,
  isoFromMs,
  movementTypeLabel,
  movementTypeTagType,
  msFromIso,
  parameterTypeLabel,
  roleLabel,
  setDisplayTimezone,
} from '../format'

describe('groupDecimal', () => {
  it('groups integer digits without touching the fraction', () => {
    expect(groupDecimal('1234567.8900')).toBe('1,234,567.8900')
    expect(groupDecimal('-1234.5')).toBe('-1,234.5')
    expect(groupDecimal('+1234')).toBe('+1,234')
    expect(groupDecimal('999')).toBe('999')
    expect(groupDecimal('0.001')).toBe('0.001')
  })

  it('returns a dash for empty input and leaves non-decimal text unchanged', () => {
    expect(groupDecimal('')).toBe('—')
    expect(groupDecimal('   ')).toBe('—')
    expect(groupDecimal('1e6')).toBe('1e6')
    expect(groupDecimal('not-a-number')).toBe('not-a-number')
  })
})

describe('formatQuantity', () => {
  it('keeps decimal strings exact and appends the unit', () => {
    expect(formatQuantity('20.00', 'pcs')).toBe('20.00 pcs')
    expect(formatQuantity('1000.500', 'g')).toBe('1,000.500 g')
    expect(formatQuantity('0', 'm')).toBe('0 m')
  })

  it('renders a dash for missing values', () => {
    expect(formatQuantity(null, 'pcs')).toBe('—')
    expect(formatQuantity(undefined)).toBe('—')
    expect(formatQuantity('', 'pcs')).toBe('—')
    expect(formatQuantity('12', null)).toBe('12')
  })
})

describe('date formatting', () => {
  afterEach(() => {
    setDisplayTimezone(undefined)
  })

  it('formats instants in the explicitly requested timezone', () => {
    expect(formatDateTime('2026-12-18T01:56:00Z', { timezone: 'UTC' })).toBe('2026-12-18 01:56')
    expect(formatDateTime('2026-12-18T01:56:00Z', { timezone: 'Asia/Shanghai' })).toBe(
      '2026-12-18 09:56',
    )
    expect(formatDateTime('2026-12-18T01:56:00Z', { timezone: 'UTC', seconds: true })).toBe(
      '2026-12-18 01:56:00',
    )
    expect(formatDate('2026-12-18T20:00:00Z', { timezone: 'Asia/Shanghai' })).toBe('2026-12-19')
  })

  it('uses the configured display timezone by default', () => {
    setDisplayTimezone('Asia/Shanghai')
    expect(formatDateTime('2026-12-18T01:56:00Z')).toBe('2026-12-18 09:56')
    expect(formatDate('2026-12-18T16:30:00Z')).toBe('2026-12-19')
    setDisplayTimezone(undefined)
    expect(formatDateTime(null)).toBe('—')
  })

  it('returns the original text for unparseable values', () => {
    expect(formatDateTime('not-a-date', { timezone: 'UTC' })).toBe('not-a-date')
    expect(formatDate('not-a-date', { timezone: 'UTC' })).toBe('not-a-date')
  })
})

describe('date picker conversions', () => {
  it('converts timestamps to ISO instants and local date strings', () => {
    expect(isoFromMs(0)).toBe('1970-01-01T00:00:00.000Z')
    expect(isoFromMs(null)).toBeNull()
    const localNoon = new Date(2026, 0, 2, 12, 0, 0).getTime()
    expect(dateStringFromMs(localNoon)).toBe('2026-01-02')
    expect(dateStringFromMs(null)).toBeNull()
    expect(msFromIso('1970-01-01T00:00:00.000Z')).toBe(0)
    expect(msFromIso(null)).toBeNull()
    expect(msFromIso('bad-date')).toBeNull()
  })
})

describe('formatFileSize', () => {
  it('formats byte counts', () => {
    expect(formatFileSize(0)).toBe('0 B')
    expect(formatFileSize(1023)).toBe('1023 B')
    expect(formatFileSize(1536)).toBe('1.5 KB')
    expect(formatFileSize(5 * 1024 * 1024)).toBe('5.0 MB')
    expect(formatFileSize(2 * 1024 * 1024 * 1024)).toBe('2.00 GB')
    expect(formatFileSize(null)).toBe('—')
  })
})

describe('label helpers', () => {
  it('maps roles and parameter types', () => {
    expect(roleLabel('Admin')).toBe('管理员')
    expect(roleLabel('Editor')).toBe('编辑者')
    expect(roleLabel('Operator')).toBe('操作员')
    expect(roleLabel('Viewer')).toBe('只读成员')
    expect(roleLabel('Custom')).toBe('Custom')
    expect(parameterTypeLabel('number')).toBe('数值')
    expect(parameterTypeLabel('unknown')).toBe('unknown')
  })

  it('maps movement types and tag types', () => {
    expect(movementTypeLabel('receive')).toBe('入库')
    expect(movementTypeLabel('transfer_out')).toBe('移库转出')
    expect(movementTypeLabel('adjustment')).toBe('盘点调整')
    expect(movementTypeLabel('reversal')).toBe('冲销')
    expect(movementTypeLabel('custom')).toBe('custom')
    expect(movementTypeTagType('receive')).toBe('success')
    expect(movementTypeTagType('reversal')).toBe('error')
    expect(movementTypeTagType('custom')).toBe('default')
  })

  it('translates known import error codes and leaves unknown codes', () => {
    expect(importIssueLabel('duplicate_row')).toBe('文件内存在重复行')
    expect(importIssueLabel('category_not_found')).toBe('分类不存在')
    expect(importIssueLabel('some_new_code')).toBe('some_new_code')
  })
})
