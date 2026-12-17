/** Typed API endpoint wrappers. Paths and payloads mirror backend routers. */

import { API_PREFIX, buildUrl, request, type QueryValue } from './client'
import type {
  AdjustRequest,
  AdjustResponse,
  AttachmentView,
  AuditLogView,
  AuthMe,
  BulkEditCommitResult,
  BulkEditPreview,
  BulkEditRequest,
  CategoryCreate,
  CategoryUpdate,
  CategoryView,
  DashboardView,
  DuplicateCandidateView,
  ImportCommitResponse,
  ImportJobView,
  ImportOptions,
  ImportPreviewResponse,
  ImportType,
  IssueRequest,
  IssueResponse,
  LocationCreate,
  LocationUpdate,
  LocationView,
  LoginRequest,
  LoginResult,
  LotView,
  ManufacturerCreate,
  ManufacturerUpdate,
  ManufacturerView,
  MovementView,
  Page,
  ParameterDefinitionCreate,
  ParameterDefinitionUpdate,
  ParameterDefinitionView,
  PartCreate,
  PartDetail,
  PartListParams,
  PartRead,
  PartUpdate,
  PasswordChange,
  PublicMeta,
  ReceiveRequest,
  ReceiveResponse,
  ReverseRequest,
  ReverseResponse,
  SettingsUpdate,
  StockItemView,
  SupplierCreate,
  SupplierPartCreate,
  SupplierPartUpdate,
  SupplierPartView,
  SupplierUpdate,
  SupplierView,
  SystemStatus,
  TagView,
  TransferRequest,
  TransferResponse,
  UserCreate,
  UserUpdate,
  UserView,
} from './types'

function q(params: Record<string, QueryValue>): Record<string, QueryValue> {
  return params
}

// ---------------------------------------------------------------- auth & meta
export const authApi = {
  meta: () => request<PublicMeta>('/meta'),
  login: (payload: LoginRequest) =>
    request<LoginResult>('/auth/local/login', {
      method: 'POST',
      json: payload,
      skipUnauthorizedHandler: true,
    }),
  me: (options: { skipUnauthorizedHandler?: boolean } = {}) =>
    request<AuthMe>('/auth/me', {
      skipUnauthorizedHandler: options.skipUnauthorizedHandler,
    }),
  logout: () => request<{ logout_url: string | null }>('/auth/logout', { method: 'POST' }),
  changePassword: (payload: PasswordChange) =>
    request<void>('/auth/password', { method: 'POST', json: payload }),
}

// ---------------------------------------------------------------- dashboard & search
export const dashboardApi = {
  get: () => request<DashboardView>('/dashboard'),
}

export const searchApi = {
  search: (text: string, limit = 8) =>
    request<Page<PartRead>>('/search', { query: q({ q: text, limit }) }),
}

// ---------------------------------------------------------------- parts
export const partsApi = {
  list: (params: PartListParams = {}) =>
    request<Page<PartRead>>('/parts', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        q: params.q,
        category_id: params.category_id,
        manufacturer_id: params.manufacturer_id,
        tag: params.tag,
        package: params.package,
        status: params.status,
        location_id: params.location_id,
        stock_status: params.stock_status,
        parameter_filters: params.parameter_filters,
        sort: params.sort,
      }),
    }),
  get: (partId: string) => request<PartDetail>(`/parts/${partId}`),
  create: (payload: PartCreate) => request<PartDetail>('/parts', { method: 'POST', json: payload }),
  update: (partId: string, payload: PartUpdate) =>
    request<PartDetail>(`/parts/${partId}`, { method: 'PATCH', json: payload }),
  archive: (partId: string, revision: number) =>
    request<PartDetail>(`/parts/${partId}/archive`, { method: 'POST', json: { revision } }),
  unarchive: (partId: string, revision: number) =>
    request<PartDetail>(`/parts/${partId}/unarchive`, { method: 'POST', json: { revision } }),
  remove: (partId: string) => request<void>(`/parts/${partId}`, { method: 'DELETE' }),
  duplicateCandidates: (params: {
    manufacturer_id?: string
    mpn?: string
    exclude_part_id?: string
  }) =>
    request<DuplicateCandidateView[]>('/parts/duplicate-candidates', {
      query: q({
        manufacturer_id: params.manufacturer_id,
        mpn: params.mpn,
        exclude_part_id: params.exclude_part_id,
      }),
    }),
  tags: () => request<TagView[]>('/tags'),
  supplierParts: (partId: string) =>
    request<SupplierPartView[]>(`/parts/${partId}/supplier-parts`),
  addSupplierPart: (partId: string, payload: SupplierPartCreate) =>
    request<SupplierPartView>(`/parts/${partId}/supplier-parts`, {
      method: 'POST',
      json: payload,
    }),
  updateSupplierPart: (partId: string, supplierPartId: string, payload: SupplierPartUpdate) =>
    request<SupplierPartView>(`/parts/${partId}/supplier-parts/${supplierPartId}`, {
      method: 'PATCH',
      json: payload,
    }),
  deleteSupplierPart: (partId: string, supplierPartId: string) =>
    request<void>(`/parts/${partId}/supplier-parts/${supplierPartId}`, { method: 'DELETE' }),
  bulkPreview: (payload: BulkEditRequest) =>
    request<BulkEditPreview>('/parts/bulk-edit/preview', { method: 'POST', json: payload }),
  bulkCommit: (payload: BulkEditRequest) =>
    request<BulkEditCommitResult>('/parts/bulk-edit', { method: 'POST', json: payload }),
}

// ---------------------------------------------------------------- categories
export const categoriesApi = {
  list: () => request<CategoryView[]>('/categories'),
  get: (categoryId: string) => request<CategoryView>(`/categories/${categoryId}`),
  parameters: (categoryId: string) =>
    request<ParameterDefinitionView[]>(`/categories/${categoryId}/parameters`),
  create: (payload: CategoryCreate) =>
    request<CategoryView>('/categories', { method: 'POST', json: payload }),
  update: (categoryId: string, payload: CategoryUpdate) =>
    request<CategoryView>(`/categories/${categoryId}`, { method: 'PATCH', json: payload }),
  createParameter: (categoryId: string, payload: ParameterDefinitionCreate) =>
    request<ParameterDefinitionView>(`/categories/${categoryId}/parameters`, {
      method: 'POST',
      json: payload,
    }),
  updateParameter: (
    categoryId: string,
    definitionId: string,
    payload: ParameterDefinitionUpdate,
  ) =>
    request<ParameterDefinitionView>(`/categories/${categoryId}/parameters/${definitionId}`, {
      method: 'PATCH',
      json: payload,
    }),
  deleteParameter: (categoryId: string, definitionId: string) =>
    request<void>(`/categories/${categoryId}/parameters/${definitionId}`, { method: 'DELETE' }),
}

// ---------------------------------------------------------------- directory
export const directoryApi = {
  listManufacturers: (params: {
    page?: number
    page_size?: number
    q?: string
    status?: string
    sort?: string
  }) =>
    request<Page<ManufacturerView>>('/manufacturers', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        q: params.q,
        status: params.status,
        sort: params.sort,
      }),
    }),
  getManufacturer: (id: string) => request<ManufacturerView>(`/manufacturers/${id}`),
  createManufacturer: (payload: ManufacturerCreate) =>
    request<ManufacturerView>('/manufacturers', { method: 'POST', json: payload }),
  updateManufacturer: (id: string, payload: ManufacturerUpdate) =>
    request<ManufacturerView>(`/manufacturers/${id}`, { method: 'PATCH', json: payload }),
  listSuppliers: (params: {
    page?: number
    page_size?: number
    q?: string
    status?: string
    sort?: string
  }) =>
    request<Page<SupplierView>>('/suppliers', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        q: params.q,
        status: params.status,
        sort: params.sort,
      }),
    }),
  getSupplier: (id: string) => request<SupplierView>(`/suppliers/${id}`),
  createSupplier: (payload: SupplierCreate) =>
    request<SupplierView>('/suppliers', { method: 'POST', json: payload }),
  updateSupplier: (id: string, payload: SupplierUpdate) =>
    request<SupplierView>(`/suppliers/${id}`, { method: 'PATCH', json: payload }),
}

// ---------------------------------------------------------------- locations & inventory
export const locationsApi = {
  list: () => request<LocationView[]>('/locations'),
  get: (locationId: string) => request<LocationView>(`/locations/${locationId}`),
  create: (payload: LocationCreate) =>
    request<LocationView>('/locations', { method: 'POST', json: payload }),
  update: (locationId: string, payload: LocationUpdate) =>
    request<LocationView>(`/locations/${locationId}`, { method: 'PATCH', json: payload }),
}

export const inventoryApi = {
  listStock: (params: {
    page?: number
    page_size?: number
    part_id?: string
    location_id?: string
    lot_id?: string
    availability?: string
    include_zero?: boolean
    q?: string
    sort?: string
  }) =>
    request<Page<StockItemView>>('/stock', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        part_id: params.part_id,
        location_id: params.location_id,
        lot_id: params.lot_id,
        availability: params.availability,
        include_zero: params.include_zero,
        q: params.q,
        sort: params.sort,
      }),
    }),
  getStock: (stockItemId: string) => request<StockItemView>(`/stock/${stockItemId}`),
  listLots: (params: {
    page?: number
    page_size?: number
    part_id?: string
    status?: string
    q?: string
    sort?: string
  }) =>
    request<Page<LotView>>('/lots', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        part_id: params.part_id,
        status: params.status,
        q: params.q,
        sort: params.sort,
      }),
    }),
  archiveLot: (lotId: string) =>
    request<LotView>(`/lots/${lotId}/archive`, { method: 'POST' }),
  listMovements: (params: {
    page?: number
    page_size?: number
    part_id?: string
    lot_id?: string
    location_id?: string
    actor_id?: string
    type?: string
    group_id?: string
    date_from?: string
    date_to?: string
    sort?: string
  }) =>
    request<Page<MovementView>>('/movements', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        part_id: params.part_id,
        lot_id: params.lot_id,
        location_id: params.location_id,
        actor_id: params.actor_id,
        type: params.type,
        group_id: params.group_id,
        date_from: params.date_from,
        date_to: params.date_to,
        sort: params.sort,
      }),
    }),
  receive: (payload: ReceiveRequest, idempotencyKey: string) =>
    request<ReceiveResponse>('/inventory/receive', {
      method: 'POST',
      json: payload,
      idempotencyKey,
    }),
  issue: (payload: IssueRequest, idempotencyKey: string) =>
    request<IssueResponse>('/inventory/issue', {
      method: 'POST',
      json: payload,
      idempotencyKey,
    }),
  transfer: (payload: TransferRequest, idempotencyKey: string) =>
    request<TransferResponse>('/inventory/transfer', {
      method: 'POST',
      json: payload,
      idempotencyKey,
    }),
  adjust: (payload: AdjustRequest, idempotencyKey: string) =>
    request<AdjustResponse>('/inventory/adjust', {
      method: 'POST',
      json: payload,
      idempotencyKey,
    }),
  reverse: (payload: ReverseRequest, idempotencyKey: string) =>
    request<ReverseResponse>('/inventory/reverse', {
      method: 'POST',
      json: payload,
      idempotencyKey,
    }),
}

// ---------------------------------------------------------------- attachments
export const attachmentsApi = {
  list: (partId: string) => request<AttachmentView[]>(`/parts/${partId}/attachments`),
  upload: (partId: string, form: FormData) =>
    request<AttachmentView>(`/parts/${partId}/attachments`, { method: 'POST', form }),
  remove: (partId: string, attachmentId: string) =>
    request<void>(`/parts/${partId}/attachments/${attachmentId}`, { method: 'DELETE' }),
  downloadUrl: (attachmentId: string) => `${API_PREFIX}/attachments/${attachmentId}/download`,
}

// ---------------------------------------------------------------- imports & exports
export const importsApi = {
  preview: (importType: ImportType, file: File, options?: ImportOptions) => {
    const form = new FormData()
    form.append('import_type', importType)
    form.append('file', file, file.name)
    if (options) form.append('options', JSON.stringify(options))
    return request<ImportPreviewResponse>('/imports/preview', { method: 'POST', form })
  },
  commit: (jobId: string, selectedRows: number[] | null) =>
    request<ImportCommitResponse>(`/imports/${jobId}/commit`, {
      method: 'POST',
      json: { selected_rows: selectedRows },
    }),
  list: (params: {
    page?: number
    page_size?: number
    import_type?: string
    status?: string
    actor_id?: string
    sort?: string
  }) =>
    request<Page<ImportJobView>>('/imports', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        import_type: params.import_type,
        status: params.status,
        actor_id: params.actor_id,
        sort: params.sort,
      }),
    }),
  get: (jobId: string) => request<ImportJobView>(`/imports/${jobId}`),
}

export function exportUrl(resource: 'parts' | 'stock' | 'movements', params: Record<string, QueryValue>): string {
  return buildUrl(`/exports/${resource}`, params)
}

// ---------------------------------------------------------------- system admin
export const systemApi = {
  status: () => request<SystemStatus>('/settings'),
  updateSettings: (payload: SettingsUpdate) =>
    request<SystemStatus>('/settings', { method: 'PATCH', json: payload }),
  listUsers: (params: { page?: number; page_size?: number; q?: string; status?: string; sort?: string }) =>
    request<Page<UserView>>('/users', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        q: params.q,
        status: params.status,
        sort: params.sort,
      }),
    }),
  createUser: (payload: UserCreate) => request<UserView>('/users', { method: 'POST', json: payload }),
  updateUser: (userId: string, payload: UserUpdate) =>
    request<UserView>(`/users/${userId}`, { method: 'PATCH', json: payload }),
  listAuditLogs: (params: {
    page?: number
    page_size?: number
    action?: string
    actor_id?: string
    target_type?: string
    target_id?: string
    result?: string
    date_from?: string
    date_to?: string
    sort?: string
  }) =>
    request<Page<AuditLogView>>('/audit-logs', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        action: params.action,
        actor_id: params.actor_id,
        target_type: params.target_type,
        target_id: params.target_id,
        result: params.result,
        date_from: params.date_from,
        date_to: params.date_to,
        sort: params.sort,
      }),
    }),
}
