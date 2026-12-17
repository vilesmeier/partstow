import { describe, expect, it } from 'vitest'

import { IdempotentRequest, createIdempotencyKey } from '../idempotency'

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

describe('createIdempotencyKey', () => {
  it('generates unique UUIDs', () => {
    const first = createIdempotencyKey()
    const second = createIdempotencyKey()
    expect(first).toMatch(UUID_PATTERN)
    expect(second).toMatch(UUID_PATTERN)
    expect(first).not.toBe(second)
  })
})

describe('IdempotentRequest', () => {
  it('reuses the key for retries of an identical payload', () => {
    const gate = new IdempotentRequest()
    const payload = { stock_item_id: 's1', quantity: '5', reason: null }
    const first = gate.keyFor(payload)
    expect(gate.keyFor({ ...payload })).toBe(first)
    expect(gate.currentKey).toBe(first)
  })

  it('rotates the key when the payload changes', () => {
    const gate = new IdempotentRequest()
    const first = gate.keyFor({ quantity: '5' })
    const second = gate.keyFor({ quantity: '6' })
    expect(second).not.toBe(first)
    expect(gate.keyFor({ quantity: '6' })).toBe(second)
    expect(gate.keyFor({ quantity: '5' })).not.toBe(second)
  })

  it('resets so a fresh form submission gets a new key', () => {
    const gate = new IdempotentRequest()
    expect(gate.currentKey).toBeNull()
    const first = gate.keyFor({ quantity: '5' })
    gate.reset()
    expect(gate.currentKey).toBeNull()
    expect(gate.keyFor({ quantity: '5' })).not.toBe(first)
  })
})
