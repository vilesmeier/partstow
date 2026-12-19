/** Typed API endpoint wrappers. Paths and payloads mirror backend routers. */

import { API_PREFIX, buildUrl, request, type QueryValue } from './client'
import type {
  AdjustRequest,
  AdjustResponse,
  AlternativePartCreate,
  AlternativePartUpdate,
  AlternativePartView,
  ApiTokenCreate,
  ApiTokenCreated,
  ApiTokenView,
  AttachmentView,
  AuditLogView,
  AuthMe,
  BomChildVersionRef,
  BomCopyRequest,
  BomCreate,
  BomItemBatchRequest,
  BomItemBatchResult,
  BomItemCreate,
  BomItemUpdate,
  BomItemView,
  BomPlanAnalysisView,
  SubassemblyUpgradeView,
  SubBomUsageView,
  BomPlanConversionRequest,
  BomPlanConversionResult,
  BomPlanRequest,
  BomTreeView,
  BomUpdate,
  BomVersionCreate,
  BomVersionDetail,
  BomVersionDiffView,
  BomVersionUpdate,
  BomVersionValidationView,
  BomView,
  ImportTemplateCreate,
  ImportTemplateView,
  BulkEditCommitResult,
  BulkEditPreview,
  BulkEditRequest,
  CategoryCreate,
  CategoryUpdate,
  CategoryView,
  DashboardView,
  DuplicateCandidateView,
  ExternalApplyRequest,
  ExternalApplyResponse,
  ExternalCandidate,
  ExternalCompareRequest,
  ExternalCompareResponse,
  ExternalMapRequest,
  ExternalMapResponse,
  ExternalPartCreateRequest,
  ExternalProviderConfigUpdate,
  ExternalProviderInfo,
  ExternalSearchParams,
  ExternalSearchResponse,
  ImportCommitResponse,
  ImportJobView,
  ImportOptions,
  ImportPreviewResponse,
  ImportType,
  IssueRequest,
  IssueResponse,
  LowStockGenerateRequest,
  LowStockGenerationResult,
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
  ProjectCreate,
  ProjectDetail,
  ProjectOwnerOptionView,
  ProjectUpdate,
  ProjectView,
  ProviderTestResult,
  PublicMeta,
  PurchaseMergePreview,
  PurchaseMergeRequest,
  PurchaseOrderAdjust,
  PurchaseOrderConfirm,
  PurchaseOrderCreate,
  PurchaseOrderDetail,
  PurchaseOrderDraftUpdate,
  PurchaseOrderFromRequestsCreate,
  PurchaseOrderSummary,
  PurchaseReceiptCreate,
  PurchaseReceiptResult,
  PurchaseRequestCreate,
  PurchaseRequestDetail,
  PurchaseRequestUpdate,
  PurchaseRequestView,
  ReceiveRequest,
  ReceiveResponse,
  ReverseRequest,
  ReverseResponse,
  SettingsUpdate,
  ShortageConversionRequest,
  ShortageConversionResult,
  ShortageView,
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
  WhereUsedView,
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
  alternatives: (partId: string) =>
    request<AlternativePartView[]>(`/parts/${partId}/alternatives`),
  addAlternative: (partId: string, payload: AlternativePartCreate) =>
    request<AlternativePartView>(`/parts/${partId}/alternatives`, {
      method: 'POST',
      json: payload,
    }),
  updateAlternative: (partId: string, alternativeId: string, payload: AlternativePartUpdate) =>
    request<AlternativePartView>(`/parts/${partId}/alternatives/${alternativeId}`, {
      method: 'PATCH',
      json: payload,
    }),
  deleteAlternative: (partId: string, alternativeId: string) =>
    request<void>(`/parts/${partId}/alternatives/${alternativeId}`, { method: 'DELETE' }),
  bulkPreview: (payload: BulkEditRequest) =>
    request<BulkEditPreview>('/parts/bulk-edit/preview', { method: 'POST', json: payload }),
  bulkCommit: (payload: BulkEditRequest) =>
    request<BulkEditCommitResult>('/parts/bulk-edit', { method: 'POST', json: payload }),
  whereUsed: (
    partId: string,
    params: {
      page?: number
      page_size?: number
      project_id?: string
      bom_id?: string
      state?: string
      bom_type?: string
      version_scope?: string
      reference_scope?: string
      include_subassemblies?: boolean
    } = {},
  ) =>
    request<Page<WhereUsedView>>(`/parts/${partId}/where-used`, {
      query: q({
        page: params.page,
        page_size: params.page_size,
        project_id: params.project_id,
        bom_id: params.bom_id,
        state: params.state,
        bom_type: params.bom_type,
        version_scope: params.version_scope,
        reference_scope: params.reference_scope,
        include_subassemblies: params.include_subassemblies,
      }),
    }),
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
    project_id?: string
    bom_version_id?: string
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
        project_id: params.project_id,
        bom_version_id: params.bom_version_id,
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
  previewUrl: (attachmentId: string) => `${API_PREFIX}/attachments/${attachmentId}/preview`,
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
  templates: (importType = 'bom') =>
    request<ImportTemplateView[]>('/import-templates', {
      query: q({ import_type: importType }),
    }),
  createTemplate: (payload: ImportTemplateCreate) =>
    request<ImportTemplateView>('/import-templates', { method: 'POST', json: payload }),
  removeTemplate: (templateId: string) =>
    request<void>(`/import-templates/${encodeURIComponent(templateId)}`, {
      method: 'DELETE',
    }),
}

export function exportUrl(
  resource:
    | 'parts'
    | 'stock'
    | 'movements'
    | 'bom'
    | 'bom-hierarchy'
    | 'bom-exploded'
    | 'bom-aggregate'
    | 'bom-diff'
    | 'where-used'
    | 'shortage'
    | 'purchase-requests'
    | 'purchase-orders',
  params: Record<string, QueryValue>,
): string {
  return buildUrl(`/exports/${resource}`, params)
}

// ---------------------------------------------------------------- projects & BOMs
export const projectsApi = {
  list: (params: {
    page?: number
    page_size?: number
    q?: string
    status?: string
    owner_id?: string
    sort?: string
  } = {}) =>
    request<Page<ProjectView>>('/projects', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        q: params.q,
        status: params.status,
        owner_id: params.owner_id,
        sort: params.sort,
      }),
    }),
  get: (projectId: string) => request<ProjectDetail>(`/projects/${projectId}`),
  create: (payload: ProjectCreate) =>
    request<ProjectDetail>('/projects', { method: 'POST', json: payload }),
  update: (projectId: string, payload: ProjectUpdate) =>
    request<ProjectDetail>(`/projects/${projectId}`, { method: 'PATCH', json: payload }),
  archive: (projectId: string) =>
    request<ProjectDetail>(`/projects/${projectId}/archive`, { method: 'POST' }),
  unarchive: (projectId: string) =>
    request<ProjectDetail>(`/projects/${projectId}/unarchive`, { method: 'POST' }),
  ownerOptions: () => request<ProjectOwnerOptionView[]>('/projects/owner-options'),
  listBoms: (projectId: string) => request<BomView[]>(`/projects/${projectId}/boms`),
  createBom: (projectId: string, payload: BomCreate) =>
    request<BomView>(`/projects/${projectId}/boms`, { method: 'POST', json: payload }),
}

export const bomsApi = {
  list: (params: {
    page?: number
    page_size?: number
    q?: string
    project_id?: string
    bom_type?: string
    status?: string
    sort?: string
  } = {}) =>
    request<Page<BomView>>('/boms', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        q: params.q,
        project_id: params.project_id,
        bom_type: params.bom_type,
        status: params.status,
        sort: params.sort,
      }),
    }),
  get: (bomId: string) => request<BomView>(`/boms/${bomId}`),
  update: (bomId: string, payload: BomUpdate) =>
    request<BomView>(`/boms/${bomId}`, { method: 'PATCH', json: payload }),
  archive: (bomId: string) => request<BomView>(`/boms/${bomId}/archive`, { method: 'POST' }),
  unarchive: (bomId: string) => request<BomView>(`/boms/${bomId}/unarchive`, { method: 'POST' }),
  copy: (bomId: string, payload: BomCopyRequest) =>
    request<BomView>(`/boms/${bomId}/copy`, { method: 'POST', json: payload }),
  createVersion: (bomId: string, payload: BomVersionCreate) =>
    request<BomVersionDetail>(`/boms/${bomId}/versions`, { method: 'POST', json: payload }),
  whereUsed: (
    bomId: string,
    params: {
      page?: number
      page_size?: number
      version_id?: string
      project_id?: string
      state?: string
      bom_type?: string
      include_indirect?: boolean
      outdated_only?: boolean
    } = {},
  ) =>
    request<Page<SubBomUsageView>>(`/boms/${bomId}/where-used`, {
      query: q({
        page: params.page,
        page_size: params.page_size,
        version_id: params.version_id,
        project_id: params.project_id,
        state: params.state,
        bom_type: params.bom_type,
        include_indirect: params.include_indirect,
        outdated_only: params.outdated_only,
      }),
    }),
}

export const bomVersionsApi = {
  get: (versionId: string) => request<BomVersionDetail>(`/bom-versions/${versionId}`),
  update: (versionId: string, payload: BomVersionUpdate) =>
    request<BomVersionDetail>(`/bom-versions/${versionId}`, {
      method: 'PATCH',
      json: payload,
    }),
  options: (params: { q?: string; limit?: number; exclude_version_id?: string } = {}) =>
    request<BomChildVersionRef[]>('/bom-versions/options', {
      query: q({
        q: params.q,
        limit: params.limit,
        exclude_version_id: params.exclude_version_id,
      }),
    }),
  diff: (versionId: string, otherVersionId: string, plannedQuantity = 1) =>
    request<BomVersionDiffView>(`/bom-versions/${versionId}/diff`, {
      query: q({
        other_version_id: otherVersionId,
        planned_quantity: plannedQuantity,
      }),
    }),
  validation: (versionId: string) =>
    request<BomVersionValidationView>(`/bom-versions/${versionId}/validation`),
  tree: (versionId: string, plannedQuantity?: number) =>
    request<BomTreeView>(`/bom-versions/${versionId}/tree`, {
      query: q({ planned_quantity: plannedQuantity }),
    }),
  upgrades: (versionId: string) =>
    request<SubassemblyUpgradeView[]>(`/bom-versions/${versionId}/subassembly-upgrades`),
  shortage: (versionId: string, plannedQuantity: number) =>
    request<ShortageView>(`/bom-versions/${versionId}/shortage`, {
      query: q({ planned_quantity: plannedQuantity }),
    }),
  createItem: (versionId: string, payload: BomItemCreate) =>
    request<BomItemView>(`/bom-versions/${versionId}/items`, {
      method: 'POST',
      json: payload,
    }),
  updateItem: (versionId: string, itemId: string, payload: BomItemUpdate) =>
    request<BomItemView>(`/bom-versions/${versionId}/items/${itemId}`, {
      method: 'PATCH',
      json: payload,
    }),
  deleteItem: (versionId: string, itemId: string) =>
    request<void>(`/bom-versions/${versionId}/items/${itemId}`, { method: 'DELETE' }),
  batchItems: (versionId: string, payload: BomItemBatchRequest) =>
    request<BomItemBatchResult>(`/bom-versions/${versionId}/items/batch`, {
      method: 'POST',
      json: payload,
    }),
  release: (versionId: string) =>
    request<BomVersionDetail>(`/bom-versions/${versionId}/release`, { method: 'POST' }),
  archive: (versionId: string) =>
    request<BomVersionDetail>(`/bom-versions/${versionId}/archive`, { method: 'POST' }),
  convertToPurchaseRequests: (versionId: string, payload: ShortageConversionRequest) =>
    request<ShortageConversionResult>(`/bom-versions/${versionId}/purchase-requests`, {
      method: 'POST',
      json: payload,
    }),
}

// ---------------------------------------------------------------- purchase
export const purchaseRequestsApi = {
  list: (params: {
    page?: number
    page_size?: number
    q?: string
    state?: string
    source_type?: string
    project_id?: string
    bom_version_id?: string
    part_id?: string
    sort?: string
  } = {}) =>
    request<Page<PurchaseRequestView>>('/purchase-requests', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        q: params.q,
        state: params.state,
        source_type: params.source_type,
        project_id: params.project_id,
        bom_version_id: params.bom_version_id,
        part_id: params.part_id,
        sort: params.sort,
      }),
    }),
  get: (requestId: string) =>
    request<PurchaseRequestDetail>(`/purchase-requests/${requestId}`),
  create: (payload: PurchaseRequestCreate) =>
    request<PurchaseRequestDetail>('/purchase-requests', { method: 'POST', json: payload }),
  update: (requestId: string, payload: PurchaseRequestUpdate) =>
    request<PurchaseRequestDetail>(`/purchase-requests/${requestId}`, {
      method: 'PATCH',
      json: payload,
    }),
  confirm: (requestId: string) =>
    request<PurchaseRequestDetail>(`/purchase-requests/${requestId}/confirm`, {
      method: 'POST',
    }),
  cancel: (requestId: string) =>
    request<PurchaseRequestDetail>(`/purchase-requests/${requestId}/cancel`, {
      method: 'POST',
    }),
  fromLowStock: (payload: LowStockGenerateRequest) =>
    request<LowStockGenerationResult>('/purchase-requests/from-low-stock', {
      method: 'POST',
      json: payload,
    }),
  mergePreview: (payload: PurchaseMergeRequest) =>
    request<PurchaseMergePreview>('/purchase-requests/merge-preview', {
      method: 'POST',
      json: payload,
    }),
  fromShortagePlan: (payload: BomPlanConversionRequest) =>
    request<BomPlanConversionResult>('/purchase-requests/from-shortage-plan', {
      method: 'POST',
      json: payload,
    }),
}

export const shortagePlansApi = {
  analyze: (payload: BomPlanRequest) =>
    request<BomPlanAnalysisView>('/shortage-plans/analyze', {
      method: 'POST',
      json: payload,
    }),
}

export const purchaseOrdersApi = {
  list: (params: {
    page?: number
    page_size?: number
    q?: string
    state?: string
    supplier_id?: string
    part_id?: string
    ordered_from?: string
    ordered_to?: string
    sort?: string
  } = {}) =>
    request<Page<PurchaseOrderSummary>>('/purchase-orders', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        q: params.q,
        state: params.state,
        supplier_id: params.supplier_id,
        part_id: params.part_id,
        ordered_from: params.ordered_from,
        ordered_to: params.ordered_to,
        sort: params.sort,
      }),
    }),
  get: (orderId: string) => request<PurchaseOrderDetail>(`/purchase-orders/${orderId}`),
  create: (payload: PurchaseOrderCreate) =>
    request<PurchaseOrderDetail>('/purchase-orders', { method: 'POST', json: payload }),
  createFromRequests: (payload: PurchaseOrderFromRequestsCreate) =>
    request<PurchaseOrderDetail>('/purchase-orders/from-requests', {
      method: 'POST',
      json: payload,
    }),
  update: (orderId: string, payload: PurchaseOrderDraftUpdate) =>
    request<PurchaseOrderDetail>(`/purchase-orders/${orderId}`, {
      method: 'PATCH',
      json: payload,
    }),
  confirm: (orderId: string, payload: PurchaseOrderConfirm = {}) =>
    request<PurchaseOrderDetail>(`/purchase-orders/${orderId}/confirm`, {
      method: 'POST',
      json: payload,
    }),
  cancel: (orderId: string) =>
    request<PurchaseOrderDetail>(`/purchase-orders/${orderId}/cancel`, { method: 'POST' }),
  close: (orderId: string) =>
    request<PurchaseOrderDetail>(`/purchase-orders/${orderId}/close`, { method: 'POST' }),
  adjust: (orderId: string, payload: PurchaseOrderAdjust) =>
    request<PurchaseOrderDetail>(`/purchase-orders/${orderId}/adjust`, {
      method: 'POST',
      json: payload,
    }),
  confirmReceipt: (orderId: string, payload: PurchaseReceiptCreate, idempotencyKey: string) =>
    request<PurchaseReceiptResult>(`/purchase-orders/${orderId}/receipts`, {
      method: 'POST',
      json: payload,
      idempotencyKey,
    }),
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

// ---------------------------------------------------------------- API tokens
export const apiTokensApi = {
  list: (params: { all?: boolean; user_id?: string } = {}) =>
    request<ApiTokenView[]>('/api-tokens', {
      query: q({ all: params.all ? true : undefined, user_id: params.user_id }),
    }),
  create: (payload: ApiTokenCreate) =>
    request<ApiTokenCreated>('/api-tokens', { method: 'POST', json: payload }),
  revoke: (tokenId: string) =>
    request<ApiTokenView>(`/api-tokens/${tokenId}/revoke`, { method: 'POST' }),
}

// ---------------------------------------------------------------- external providers
export const externalApi = {
  providers: () => request<ExternalProviderInfo[]>('/external/providers'),
  updateProvider: (provider: string, payload: ExternalProviderConfigUpdate) =>
    request<ExternalProviderInfo>(`/external/providers/${provider}`, {
      method: 'PATCH',
      json: payload,
    }),
  testProvider: (provider: string) =>
    request<ProviderTestResult>(`/external/providers/${provider}/test`, { method: 'POST' }),
  search: (params: ExternalSearchParams) =>
    request<ExternalSearchResponse>('/external/search', {
      query: q({
        provider: params.provider,
        mpn: params.mpn,
        sku: params.sku,
        keyword: params.keyword,
        manufacturer: params.manufacturer,
        page: params.page,
        page_size: params.page_size,
      }),
    }),
  detail: (provider: string, externalId: string) =>
    request<ExternalCandidate>(`/external/${provider}/items/${encodeURIComponent(externalId)}`),
  mapParameters: (payload: ExternalMapRequest) =>
    request<ExternalMapResponse>('/external/map', { method: 'POST', json: payload }),
  compare: (payload: ExternalCompareRequest) =>
    request<ExternalCompareResponse>('/external/compare', { method: 'POST', json: payload }),
  apply: (payload: ExternalApplyRequest) =>
    request<ExternalApplyResponse>('/external/apply', { method: 'POST', json: payload }),
  createPart: (payload: ExternalPartCreateRequest) =>
    request<ExternalApplyResponse>('/external/parts', { method: 'POST', json: payload }),
}

// ---------------------------------------------------------------- v1.1 AI, comparison, webhooks, MCP
export const aiApi = {
  config: () => request<import('./types').AiProviderInfo>('/ai/config'),
  info: () => request<import('./types').AiPublicInfo>('/ai/info'),
  updateConfig: (payload: import('./types').AiProviderConfigUpdate) =>
    request<import('./types').AiProviderInfo>('/ai/config', { method: 'PATCH', json: payload }),
  testConnection: () =>
    request<import('./types').AiConnectionTestResult>('/ai/config/test', { method: 'POST' }),
  jobs: (params: { page?: number; page_size?: number; kind?: string; status?: string } = {}) =>
    request<Page<import('./types').AiJobView>>('/ai/jobs', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        kind: params.kind,
        status: params.status,
      }),
    }),
  job: (jobId: string) => request<import('./types').AiJobDetail>(`/ai/jobs/${jobId}`),
  createPartCandidate: (payload: {
    mpn?: string | null
    supplier_sku?: string | null
    description?: string | null
    datasheet_attachment_id?: string | null
    part_id?: string | null
    category_id?: string | null
    instructions?: string | null
    confirm_send: boolean
  }) =>
    request<import('./types').AiJobView>('/ai/part-candidates', {
      method: 'POST',
      json: payload,
    }),
  parseDatasheet: (payload: {
    part_id: string
    attachment_id: string
    instructions?: string | null
    confirm_send: boolean
  }) =>
    request<import('./types').AiJobView>('/ai/datasheets/parse', {
      method: 'POST',
      json: payload,
    }),
  extractions: (params: {
    page?: number
    page_size?: number
    part_id?: string
    job_id?: string
    status?: string
  } = {}) =>
    request<Page<import('./types').AiExtractionCandidateView>>('/ai/extractions', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        part_id: params.part_id,
        job_id: params.job_id,
        status: params.status,
      }),
    }),
  updateExtraction: (candidateId: string, payload: import('./types').AiExtractionCandidateUpdate) =>
    request<import('./types').AiExtractionCandidateView>(`/ai/extractions/${candidateId}`, {
      method: 'PATCH',
      json: payload,
    }),
  applyExtractions: (payload: { part_id: string; candidate_ids: string[]; revision: number }) =>
    request<import('./types').PartDetail>('/ai/extractions/apply', {
      method: 'POST',
      json: payload,
    }),
  search: (payload: { query: string; confirm_send: boolean; limit?: number }) =>
    request<import('./types').AiSearchResponse>('/ai/search', { method: 'POST', json: payload }),
  compareSummary: (payload: {
    part_ids: string[]
    parameter_keys?: string[] | null
    criteria?: import('./types').ComparisonCriterion[]
    package?: string | null
    min_available?: string | null
    confirm_send: boolean
  }) =>
    request<import('./types').AiCompareSummaryResponse>('/ai/compare-summary', {
      method: 'POST',
      json: payload,
    }),
  bomDiffSummary: (payload: {
    base_version_id: string
    other_version_id: string
    planned_quantity?: number
    confirm_send: boolean
  }) =>
    request<import('./types').AiBomSummaryResponse>('/ai/bom-diff-summary', {
      method: 'POST',
      json: payload,
    }),
  bomShortageSummary: (payload: {
    bom_version_id: string
    planned_quantity?: number
    confirm_send: boolean
  }) =>
    request<import('./types').AiBomSummaryResponse>('/ai/bom-shortage-summary', {
      method: 'POST',
      json: payload,
    }),
  importSummary: (payload: { import_job_id: string; confirm_send: boolean }) =>
    request<import('./types').AiBomSummaryResponse>('/ai/import-summary', {
      method: 'POST',
      json: payload,
    }),
  bomItemCandidate: (payload: {
    bom_item_id: string
    category_id?: string | null
    instructions?: string | null
    confirm_send: boolean
  }) =>
    request<import('./types').AiJobView>('/ai/bom-item-candidates', {
      method: 'POST',
      json: payload,
    }),
}

export const comparisonApi = {
  parts: (payload: {
    part_ids: string[]
    parameter_keys?: string[] | null
    criteria?: import('./types').ComparisonCriterion[]
    package?: string | null
    min_available?: string | null
  }) =>
    request<import('./types').ComparisonResult>('/compare/parts', {
      method: 'POST',
      json: payload,
    }),
}

export const webhooksApi = {
  events: () => request<import('./types').WebhookEventTypeView[]>('/webhooks/events'),
  list: () => request<import('./types').WebhookSubscriptionView[]>('/webhooks/subscriptions'),
  create: (payload: import('./types').WebhookSubscriptionCreate) =>
    request<import('./types').WebhookSubscriptionCreated>('/webhooks/subscriptions', {
      method: 'POST',
      json: payload,
    }),
  update: (subscriptionId: string, payload: import('./types').WebhookSubscriptionUpdate) =>
    request<import('./types').WebhookSubscriptionView>(`/webhooks/subscriptions/${subscriptionId}`, {
      method: 'PATCH',
      json: payload,
    }),
  remove: (subscriptionId: string) =>
    request<void>(`/webhooks/subscriptions/${subscriptionId}`, { method: 'DELETE' }),
  rotateSecret: (subscriptionId: string) =>
    request<import('./types').WebhookSecretRotateResponse>(
      `/webhooks/subscriptions/${subscriptionId}/rotate-secret`,
      { method: 'POST' },
    ),
  test: (subscriptionId: string) =>
    request<import('./types').WebhookTestResult>(`/webhooks/subscriptions/${subscriptionId}/test`, {
      method: 'POST',
    }),
  deliveries: (params: {
    page?: number
    page_size?: number
    subscription_id?: string
    status?: string
    event_type?: string
  } = {}) =>
    request<Page<import('./types').WebhookDeliveryView>>('/webhooks/deliveries', {
      query: q({
        page: params.page,
        page_size: params.page_size,
        subscription_id: params.subscription_id,
        status: params.status,
        event_type: params.event_type,
      }),
    }),
  retryDelivery: (deliveryId: string) =>
    request<import('./types').WebhookDeliveryView>(`/webhooks/deliveries/${deliveryId}/retry`, {
      method: 'POST',
    }),
}

export const mcpApi = {
  status: () => request<import('./types').McpStatusView>('/mcp/status'),
  update: (enabled: boolean) =>
    request<import('./types').McpStatusView>('/mcp/settings', {
      method: 'PATCH',
      json: { enabled },
    }),
}
