import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { __resetClientForTests, setCsrfToken } from '../client'
import {
  aiApi,
  apiTokensApi,
  bomVersionsApi,
  bomsApi,
  externalApi,
  exportUrl,
  importsApi,
  partsApi,
  purchaseRequestsApi,
  shortagePlansApi,
} from '../endpoints'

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

  it('wires BOM v1.2 batch, diff, child options and where-used endpoints', async () => {
    await bomVersionsApi.batchItems('v1', {
      updates: [{ item_id: 'i1', dnp: true }],
      creates: [{ quantity: '1', designators: 'R1-R2' }],
      deletes: ['i2'],
    })
    const [batchUrl, batchInit] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(batchUrl).toBe('/api/v1/bom-versions/v1/items/batch')
    expect(batchInit.method).toBe('POST')
    expect(JSON.parse(String(batchInit.body))).toEqual({
      updates: [{ item_id: 'i1', dnp: true }],
      creates: [{ quantity: '1', designators: 'R1-R2' }],
      deletes: ['i2'],
    })
    await bomVersionsApi.diff('v1', 'v2')
    expect(fetchMock.mock.calls[1][0]).toBe(
      '/api/v1/bom-versions/v1/diff?other_version_id=v2&planned_quantity=1',
    )
    await bomVersionsApi.options({ limit: 100, exclude_version_id: 'v1' })
    expect(fetchMock.mock.calls[2][0]).toBe(
      '/api/v1/bom-versions/options?limit=100&exclude_version_id=v1',
    )
    await partsApi.whereUsed('p1', {
      state: 'released',
      include_subassemblies: false,
      page: 2,
      page_size: 10,
    })
    expect(fetchMock.mock.calls[3][0]).toBe(
      '/api/v1/parts/p1/where-used?page=2&page_size=10&state=released&include_subassemblies=false',
    )
    expect(
      exportUrl('bom-exploded', { bom_version_id: 'v1', format: 'xlsx' }),
    ).toBe('/api/v1/exports/bom-exploded?bom_version_id=v1&format=xlsx')
    expect(
      exportUrl('where-used', { part_id: 'p1', include_subassemblies: true, format: 'csv' }),
    ).toBe('/api/v1/exports/where-used?part_id=p1&include_subassemblies=true&format=csv')
  })

  it('wires BOM v1.2 orchestration, planning, templates and AI summaries', async () => {
    await bomsApi.list({
      page: 2,
      page_size: 20,
      q: 'main',
      project_id: 'p1',
      bom_type: 'pcb',
      status: 'active',
    })
    expect(fetchMock.mock.calls[0][0]).toBe(
      '/api/v1/boms?page=2&page_size=20&q=main&project_id=p1&bom_type=pcb&status=active',
    )
    await bomsApi.copy('b1', {
      project_id: 'p2',
      code: 'COPY',
      name: 'Copy',
      version: 'V1',
      source_version_id: 'v1',
      note: 'copy note',
    })
    const [copyUrl, copyInit] = fetchMock.mock.calls[1] as [string, RequestInit]
    expect(copyUrl).toBe('/api/v1/boms/b1/copy')
    expect(copyInit.method).toBe('POST')
    expect(JSON.parse(String(copyInit.body))).toMatchObject({
      project_id: 'p2',
      source_version_id: 'v1',
    })
    await bomsApi.archive('b1')
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/boms/b1/archive')

    await bomVersionsApi.validation('v1')
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/bom-versions/v1/validation')
    await bomVersionsApi.tree('v1', 4)
    expect(fetchMock.mock.calls[4][0]).toBe(
      '/api/v1/bom-versions/v1/tree?planned_quantity=4',
    )
    await bomVersionsApi.upgrades('v1')
    expect(fetchMock.mock.calls[5][0]).toBe(
      '/api/v1/bom-versions/v1/subassembly-upgrades',
    )

    await partsApi.whereUsed('p1', {
      bom_type: 'board',
      version_scope: 'current',
      reference_scope: 'indirect',
    })
    expect(fetchMock.mock.calls[6][0]).toBe(
      '/api/v1/parts/p1/where-used?bom_type=board&version_scope=current&reference_scope=indirect',
    )

    await importsApi.templates('bom')
    expect(fetchMock.mock.calls[7][0]).toBe('/api/v1/import-templates?import_type=bom')
    await importsApi.createTemplate({
      name: 'custom',
      field_mapping: { Designator: 'designators', Qty: 'quantity' },
    })
    const [templateUrl, templateInit] = fetchMock.mock.calls[8] as [string, RequestInit]
    expect(templateUrl).toBe('/api/v1/import-templates')
    expect(templateInit.method).toBe('POST')

    await shortagePlansApi.analyze({
      roots: [{ bom_version_id: 'v1', planned_quantity: 2 }],
      confirm_overlap: false,
    })
    const [planUrl, planInit] = fetchMock.mock.calls[9] as [string, RequestInit]
    expect(planUrl).toBe('/api/v1/shortage-plans/analyze')
    expect(JSON.parse(String(planInit.body))).toEqual({
      roots: [{ bom_version_id: 'v1', planned_quantity: 2 }],
      confirm_overlap: false,
    })
    await purchaseRequestsApi.fromShortagePlan({
      roots: [{ bom_version_id: 'v1', planned_quantity: 2 }],
      confirm_overlap: false,
      basis: 'realtime',
    })
    const [convertUrl, convertInit] = fetchMock.mock.calls[10] as [string, RequestInit]
    expect(convertUrl).toBe('/api/v1/purchase-requests/from-shortage-plan')
    expect(convertInit.method).toBe('POST')

    await aiApi.bomDiffSummary({
      base_version_id: 'v1',
      other_version_id: 'v2',
      planned_quantity: 3,
      confirm_send: true,
    })
    expect(fetchMock.mock.calls[11][0]).toBe('/api/v1/ai/bom-diff-summary')
    await aiApi.bomShortageSummary({
      bom_version_id: 'v1',
      planned_quantity: 2,
      confirm_send: true,
    })
    expect(fetchMock.mock.calls[12][0]).toBe('/api/v1/ai/bom-shortage-summary')
    await aiApi.importSummary({ import_job_id: 'j1', confirm_send: true })
    expect(fetchMock.mock.calls[13][0]).toBe('/api/v1/ai/import-summary')

    expect(
      exportUrl('bom-hierarchy', { bom_version_id: 'v1', format: 'csv' }),
    ).toBe('/api/v1/exports/bom-hierarchy?bom_version_id=v1&format=csv')
    expect(
      exportUrl('bom-aggregate', { bom_version_id: 'v1', planned_quantity: 2, format: 'xlsx' }),
    ).toBe('/api/v1/exports/bom-aggregate?bom_version_id=v1&planned_quantity=2&format=xlsx')
    expect(
      exportUrl('bom-diff', {
        bom_version_id: 'v1',
        other_version_id: 'v2',
        planned_quantity: 2,
        format: 'csv',
      }),
    ).toBe(
      '/api/v1/exports/bom-diff?bom_version_id=v1&other_version_id=v2&planned_quantity=2&format=csv',
    )
  })
})
