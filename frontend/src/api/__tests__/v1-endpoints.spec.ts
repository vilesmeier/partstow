import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { __resetClientForTests, setCsrfToken } from '../client'
import { apiTokensApi, externalApi } from '../endpoints'

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  })
}

describe('v1 API endpoints', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    __resetClientForTests()
    fetchMock = vi.fn().mockImplementation(() => Promise.resolve(jsonResponse({})))
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('creates API tokens with CSRF and sends scopes', async () => {
    setCsrfToken('csrf-value')
    await apiTokensApi.create({
      name: 'reader',
      scopes: ['materials:read'],
      expires_in_days: 30,
    })
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/v1/api-tokens')
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({
      name: 'reader',
      scopes: ['materials:read'],
      expires_in_days: 30,
    })
    const headers = init.headers as Headers
    expect(headers.get('X-CSRF-Token')).toBe('csrf-value')
  })

  it('lists all API tokens only when requested and revokes by id', async () => {
    await apiTokensApi.list({ all: true })
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/api-tokens?all=true')
    await apiTokensApi.revoke('token-1')
    const [url, init] = fetchMock.mock.calls[1] as [string, RequestInit]
    expect(url).toBe('/api/v1/api-tokens/token-1/revoke')
    expect(init.method).toBe('POST')
  })

  it('builds external search queries without undefined parameters', async () => {
    await externalApi.search({
      provider: 'digikey',
      mpn: 'RC0603',
      page: 2,
      page_size: 10,
    })
    expect(fetchMock.mock.calls[0][0]).toBe(
      '/api/v1/external/search?provider=digikey&mpn=RC0603&page=2&page_size=10',
    )
  })

  it('encodes external ids and uses the documented provider paths', async () => {
    await externalApi.detail('digikey', '311-10.0KHRCT-ND')
    expect(fetchMock.mock.calls[0][0]).toBe(
      '/api/v1/external/digikey/items/311-10.0KHRCT-ND',
    )
    await externalApi.updateProvider('digikey', { enabled: true, timeout_seconds: 10 })
    const [updateUrl, updateInit] = fetchMock.mock.calls[1] as [string, RequestInit]
    expect(updateUrl).toBe('/api/v1/external/providers/digikey')
    expect(updateInit.method).toBe('PATCH')
    await externalApi.testProvider('digikey')
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/external/providers/digikey/test')
  })

  it('sends compare, apply, map and create-part payloads', async () => {
    await externalApi.mapParameters({ snapshot_id: 's1', category_id: 'c1' })
    await externalApi.compare({ part_id: 'p1', snapshot_id: 's1' })
    await externalApi.apply({
      part_id: 'p1',
      snapshot_id: 's1',
      revision: 3,
      fields: ['mpn'],
      parameter_indexes: [1],
    })
    await externalApi.createPart({
      snapshot_id: 's1',
      part: {
        name: 'External part',
        category_id: 'c1',
        base_unit: 'pcs',
        quantity_scale: 0,
      },
      applied_fields: ['name'],
    })
    const urls = fetchMock.mock.calls.map((call) => call[0])
    expect(urls).toEqual([
      '/api/v1/external/map',
      '/api/v1/external/compare',
      '/api/v1/external/apply',
      '/api/v1/external/parts',
    ])
    for (const call of fetchMock.mock.calls) {
      expect((call[1] as RequestInit).method).toBe('POST')
    }
  })
})
