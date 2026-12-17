import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  ApiError,
  __resetClientForTests,
  buildUrl,
  request,
  setCsrfToken,
  setUnauthorizedHandler,
} from '../client'

function jsonResponse(body: unknown, init: ResponseInit = {}): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    ...init,
    headers: { 'content-type': 'application/json', ...(init.headers ?? {}) },
  })
}

describe('buildUrl', () => {
  it('prefixes /api/v1 and serializes defined, non-empty query values', () => {
    expect(buildUrl('/parts', { q: 'cap', page: 2, empty: '', missing: undefined, nil: null, zero: 0 })).toBe(
      '/api/v1/parts?q=cap&page=2&zero=0',
    )
  })

  it('does not double-prefix absolute API paths', () => {
    expect(buildUrl('/api/v1/parts')).toBe('/api/v1/parts')
    expect(buildUrl('/parts')).toBe('/api/v1/parts')
  })
})

describe('request', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    __resetClientForTests()
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    __resetClientForTests()
  })

  it('GET sends credentials but no CSRF header, even when a token is stored', async () => {
    setCsrfToken('csrf-token')
    fetchMock.mockResolvedValue(jsonResponse({ items: [] }))
    await request('/parts', { query: { page: 1 } })

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    const headers = new Headers(init.headers)
    expect(url).toBe('/api/v1/parts?page=1')
    expect(init.method).toBe('GET')
    expect(init.credentials).toBe('same-origin')
    expect(headers.get('X-CSRF-Token')).toBeNull()
  })

  it('adds X-CSRF-Token to unsafe methods and serializes JSON bodies', async () => {
    setCsrfToken('csrf-token')
    fetchMock.mockResolvedValue(jsonResponse({ id: 'part-1' }, { status: 201 }))

    const result = await request<{ id: string }>('/parts', {
      method: 'POST',
      json: { name: 'Capacitor' },
    })

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    const headers = new Headers(init.headers)
    expect(result).toEqual({ id: 'part-1' })
    expect(init.method).toBe('POST')
    expect(init.credentials).toBe('same-origin')
    expect(headers.get('X-CSRF-Token')).toBe('csrf-token')
    expect(headers.get('Content-Type')).toBe('application/json')
    expect(init.body).toBe(JSON.stringify({ name: 'Capacitor' }))
  })

  it('adds the CSRF header to DELETE requests and sends Idempotency-Key when requested', async () => {
    setCsrfToken('csrf-token')
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }))

    const result = await request('/inventory/issue', {
      method: 'POST',
      json: { stock_item_id: 's1', quantity: '1' },
      idempotencyKey: 'key-123',
    })

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    const headers = new Headers(init.headers)
    expect(result).toBeUndefined()
    expect(headers.get('X-CSRF-Token')).toBe('csrf-token')
    expect(headers.get('Idempotency-Key')).toBe('key-123')

    fetchMock.mockResolvedValue(new Response(null, { status: 204 }))
    await request('/parts/p1', { method: 'DELETE' })
    const [, deleteInit] = fetchMock.mock.calls[1] as [string, RequestInit]
    expect(new Headers(deleteInit.headers).get('X-CSRF-Token')).toBe('csrf-token')
  })

  it('sends FormData without a JSON content type', async () => {
    setCsrfToken('csrf-token')
    fetchMock.mockResolvedValue(jsonResponse({ id: 'att-1' }, { status: 201 }))
    const form = new FormData()
    form.append('title', 'Datasheet')

    await request('/parts/p1/attachments', { method: 'POST', form })

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    const headers = new Headers(init.headers)
    expect(init.body).toBeInstanceOf(FormData)
    expect(headers.get('Content-Type')).toBeNull()
    expect(headers.get('X-CSRF-Token')).toBe('csrf-token')
  })

  it('normalizes error envelopes including code, details and request_id', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        {
          code: 'stock_revision_conflict',
          message: 'Stock changed',
          details: { current_revision: 3 },
          request_id: 'req-abc',
        },
        { status: 409 },
      ),
    )

    await expect(
      request('/inventory/adjust', { method: 'POST', json: { expected_revision: 2 } }),
    ).rejects.toMatchObject({
      name: 'ApiError',
      status: 409,
      code: 'stock_revision_conflict',
      message: 'Stock changed',
      details: { current_revision: 3 },
      requestId: 'req-abc',
    })
  })

  it('uses a generic message when an error body is not JSON', async () => {
    fetchMock.mockResolvedValue(new Response('gateway failure', { status: 502 }))

    await expect(request('/parts')).rejects.toMatchObject({
      code: 'http_502',
      status: 502,
      details: null,
    })
  })

  it('calls the unauthorized handler on 401 except when skipped (login)', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fetchMock.mockImplementation(async () =>
      jsonResponse({ code: 'invalid_session', message: 'Session invalid' }, { status: 401 }),
    )

    await expect(request('/auth/me')).rejects.toBeInstanceOf(ApiError)
    expect(handler).toHaveBeenCalledTimes(1)

    await expect(
      request('/auth/local/login', {
        method: 'POST',
        json: { username: 'a', password: 'b' },
        skipUnauthorizedHandler: true,
      }),
    ).rejects.toMatchObject({ status: 401, code: 'invalid_session' })
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it('wraps network failures as a network_error ApiError', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))

    await expect(request('/parts')).rejects.toMatchObject({
      code: 'network_error',
      status: 0,
    })
  })

  it('does not add a CSRF header for unsafe requests before a token is known', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }))
    await request('/parts', { method: 'POST', json: {} })

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(new Headers(init.headers).get('X-CSRF-Token')).toBeNull()
  })
})
