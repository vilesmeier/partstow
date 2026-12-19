/**
 * TypeScript mirrors of the backend Pydantic schemas (backend/app/modules/<module>/schemas.py).
 * Keep this file in sync with the API; quantities are always decimal strings.
 */

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

export type RoleName = 'Admin' | 'Editor' | 'Operator' | 'Viewer'
export type PartyStatus = 'active' | 'disabled'
export type PartStatus = 'active' | 'inactive' | 'archived'
export type PartMutableStatus = 'active' | 'inactive'
export type LocationStatus = 'active' | 'disabled'
export type LocationAvailability = 'normal' | 'quarantine'
export type ParameterDataType = 'text' | 'number' | 'boolean' | 'enum'
export type ImportType = 'parts' | 'opening_stock' | 'bom'
export type ImportMode = 'create' | 'update'
export type ImportMatchField = 'internal_code' | 'manufacturer_mpn'
export type ImportEncoding = 'utf-8-sig' | 'utf-8' | 'gb18030'
export type BomImportStrategy = 'append' | 'update' | 'replace'

// ---------------------------------------------------------------- system
export interface UnitFamily {
  name: string
  canonical_unit: string
  units: string[]
}

export interface RoleOption {
  name: RoleName
  description: string
}

export interface PublicMeta {
  app_name: string
  version: string
  oidc_enabled: boolean
  timezone: string
  roles: RoleOption[]
  unit_families: UnitFamily[]
  inventory_unit_suggestions: string[]
  upload_max_size: number
  allowed_extensions: string[]
  import_max_rows: number
  api_scopes: ApiScopeInfo[]
}

export interface ApiScopeInfo {
  name: string
  description: string
}

export interface SystemStatus {
  version: string
  database_type: string
  schema_revision: string | null
  health: { status?: string; checks?: Record<string, string> }
  settings: { timezone?: string; oidc_group_role_mappings?: Record<string, string> }
  config: {
    base_url: string
    oidc_enabled: boolean
    oidc_issuer_url: string | null
    oidc_group_claim: string
    upload_max_size: number
    allowed_extensions: string[]
    import_max_rows: number
    session_ttl_hours: number
  }
}

export interface SettingsUpdate {
  timezone?: string
  oidc_group_role_mappings?: Record<string, RoleName>
}

export interface AuditLogView {
  id: string
  actor_id: string | null
  action: string
  target_type: string
  target_id: string | null
  result: string
  summary: string | null
  request_id: string | null
  ip_address: string | null
  details: unknown
  occurred_at: string
}

// ---------------------------------------------------------------- auth
export interface UserView {
  id: string
  username: string
  display_name: string
  email: string | null
  status: 'active' | 'disabled'
  roles: string[]
  permissions: string[]
  has_password: boolean
  is_oidc: boolean
  last_login_at: string | null
}

export interface LoginRequest {
  username: string
  password: string
}

export interface LoginResult {
  user: UserView
  csrf_token: string
  auth_method: string
  expires_at: string
}

export interface AuthMe {
  user: UserView
  csrf_token: string
  auth_method: string
  token_scopes?: string[] | null
}

export interface PasswordChange {
  current_password: string
  new_password: string
}

export interface UserCreate {
  username: string
  display_name: string
  password: string
  role: RoleName
}

export interface UserUpdate {
  display_name?: string
  role?: RoleName
  status?: 'active' | 'disabled'
  password?: string
}

// ---------------------------------------------------------------- category
export interface CategoryView {
  id: string
  parent_id: string | null
  code: string
  name: string
  status: 'active' | 'disabled'
  sort_order: number
  path: string[]
  path_ids: string[]
  child_count: number
  part_count: number
}

export interface CategoryCreate {
  parent_id?: string | null
  code: string
  name: string
  status?: 'active' | 'disabled'
  sort_order?: number
}

export interface CategoryUpdate {
  parent_id?: string | null
  code?: string
  name?: string
  status?: 'active' | 'disabled'
  sort_order?: number
}

export interface ParameterDefinitionView {
  id: string
  category_id: string
  key: string
  label: string
  data_type: ParameterDataType
  unit_family: string | null
  base_unit: string | null
  scale: number | null
  required: boolean
  min_value: string | null
  max_value: string | null
  options: string[]
  description: string | null
  sort_order: number
  inherited: boolean
  source_category_id: string
  source_category_name: string
}

export interface ParameterDefinitionCreate {
  key: string
  label: string
  data_type: ParameterDataType
  unit_family?: string | null
  base_unit?: string | null
  scale?: number | null
  required?: boolean
  min_value?: string | null
  max_value?: string | null
  options?: string[] | null
  description?: string | null
  sort_order?: number
}

export interface ParameterDefinitionUpdate {
  label?: string
  required?: boolean
  min_value?: string | null
  max_value?: string | null
  options?: string[] | null
  description?: string | null
  sort_order?: number
}

export interface ParameterValueInput {
  definition_id: string
  value: string | boolean
  unit?: string | null
}

export interface ParameterFilter {
  key: string
  min?: string | null
  max?: string | null
  unit?: string | null
}

// ---------------------------------------------------------------- directory
export interface ManufacturerView {
  id: string
  name: string
  website: string | null
  status: PartyStatus
  created_at: string
  updated_at: string
}

export interface SupplierView {
  id: string
  name: string
  website: string | null
  status: PartyStatus
  created_at: string
  updated_at: string
}

export interface ManufacturerCreate {
  name: string
  website?: string | null
  status?: PartyStatus
}

export interface ManufacturerUpdate {
  name?: string
  website?: string | null
  status?: PartyStatus
}

export interface SupplierCreate {
  name: string
  website?: string | null
  status?: PartyStatus
}

export interface SupplierUpdate {
  name?: string
  website?: string | null
  status?: PartyStatus
}

export interface TagView {
  id: string
  name: string
}

export interface SupplierPartView {
  id: string
  part_id: string
  supplier_id: string
  supplier_name: string
  sku: string
  url: string | null
  observed_at: string | null
  created_at: string
  updated_at: string
}

export interface SupplierPartCreate {
  supplier_id: string
  sku: string
  url?: string | null
  observed_at?: string | null
}

export interface SupplierPartUpdate {
  sku?: string
  url?: string | null
  observed_at?: string | null
}

// ---------------------------------------------------------------- parts
export interface PartRead {
  id: string
  internal_code: string
  name: string
  category_id: string
  category_name: string
  category_path: string[]
  manufacturer_id: string | null
  manufacturer_name: string | null
  mpn: string | null
  package: string | null
  base_unit: string
  quantity_scale: number
  min_stock: string | null
  status: PartStatus
  revision: number
  tags: string[]
  available_stock: string
  physical_stock: string
  in_transit: string
  stock_status: string
  created_at: string
  updated_at: string
}

export interface PartParameterValueView {
  definition_id: string
  key: string
  label: string
  data_type: ParameterDataType
  unit_family: string | null
  base_unit: string | null
  scale: number | null
  required: boolean
  min_value: string | null
  max_value: string | null
  options: string[]
  inherited: boolean
  source_category_id: string
  source_category_name: string
  value: string | boolean | null
  value_unit: string | null
}

export interface DuplicateCandidateView {
  id: string
  internal_code: string
  name: string
  mpn: string | null
  manufacturer_id: string | null
  manufacturer_name: string | null
  status: string
}

export interface PartDetail extends PartRead {
  description: string | null
  parameters: PartParameterValueView[]
  supplier_parts: SupplierPartView[]
  duplicate_candidates: DuplicateCandidateView[]
  project_references: PartProjectReferenceView[]
  purchase_history: PartPurchaseHistoryView[]
  external_sources: PartExternalSourceView[]
}

export interface PartExternalSourceView {
  id: string
  part_id: string
  provider: string
  external_id: string
  source_url: string | null
  queried_at: string
  applied_at: string
  applied_by: string | null
  applied_by_username: string | null
  action: string
  applied_fields: string[]
}

export interface PartProjectReferenceView {
  project_id: string
  project_code: string
  project_name: string
  bom_id: string
  bom_code: string
  bom_name: string
  bom_version_id: string
  version: string
  state: string
  bom_item_id: string
  designators: string | null
  quantity: string
  quantity_scale: number
  unit: string
  sort_order: number
  dnp: boolean
}

export interface PartPurchaseHistoryView {
  order_id: string
  order_no: string | null
  supplier_id: string
  supplier_name: string
  order_state: string
  ordered_at: string | null
  closed_at: string | null
  cancelled_at: string | null
  item_id: string
  supplier_part_id: string | null
  supplier_sku: string | null
  url: string | null
  qty_ordered: string
  qty_received: string
  qty_cancelled: string
  qty_pending: string
  unit: string
  quantity_scale: number
  created_at: string
}

export interface AlternativePartTargetView {
  id: string
  internal_code: string
  name: string
  manufacturer_name: string | null
  mpn: string | null
  package: string | null
  base_unit: string
  quantity_scale: number
  status: PartStatus
}

export interface AlternativePartView {
  id: string
  part_id: string
  alternative_part_id: string
  alternative: AlternativePartTargetView
  note: string | null
  created_at: string
  updated_at: string
}

export interface AlternativePartCreate {
  alternative_part_id: string
  note?: string | null
}

export interface AlternativePartUpdate {
  note?: string | null
}

export interface PartCreate {
  internal_code?: string | null
  name: string
  category_id: string
  manufacturer_id?: string | null
  mpn?: string | null
  package?: string | null
  description?: string | null
  base_unit: string
  quantity_scale?: number
  min_stock?: string | null
  tags?: string[]
  parameters?: ParameterValueInput[]
  status?: PartMutableStatus
  ai_source?: PartAiSourceInput | null
}

export interface PartUpdate {
  revision: number
  name?: string
  category_id?: string
  manufacturer_id?: string | null
  mpn?: string | null
  package?: string | null
  description?: string | null
  base_unit?: string
  quantity_scale?: number
  min_stock?: string | null
  tags?: string[]
  parameters?: ParameterValueInput[]
  status?: PartMutableStatus
  ai_source?: PartAiSourceInput | null
}

export interface PartListParams {
  page?: number
  page_size?: number
  q?: string
  category_id?: string
  manufacturer_id?: string
  tag?: string
  package?: string
  status?: string
  location_id?: string
  stock_status?: string
  parameter_filters?: string
  sort?: string
}

export interface BulkEditTarget {
  part_id: string
  revision: number
}

export interface BulkEditChanges {
  category_id?: string
  manufacturer_id?: string | null
  package?: string | null
  status?: PartMutableStatus
}

export interface BulkEditRequest {
  items: BulkEditTarget[]
  changes: BulkEditChanges
}

export interface BulkEditItemView {
  part_id: string
  internal_code: string
  name: string
  revision: number
  can_apply: boolean
  errors: string[]
  before: Record<string, unknown>
  after: Record<string, unknown>
}

export interface BulkEditPreview {
  items: BulkEditItemView[]
  valid_count: number
  invalid_count: number
}

export interface BulkEditCommitResult extends BulkEditPreview {
  applied_count: number
}

// ---------------------------------------------------------------- locations & inventory
export interface LocationView {
  id: string
  parent_id: string | null
  code: string
  name: string
  status: LocationStatus
  availability: LocationAvailability
  sort_order: number
  path: string[]
  path_ids: string[]
  child_count: number
  has_stock: boolean
}

export interface LocationCreate {
  parent_id?: string | null
  code: string
  name: string
  status?: LocationStatus
  availability?: LocationAvailability
  sort_order?: number
}

export interface LocationUpdate {
  parent_id?: string | null
  code?: string
  name?: string
  status?: LocationStatus
  availability?: LocationAvailability
  sort_order?: number
}

export interface LotView {
  id: string
  part_id: string
  part_internal_code: string
  part_name: string
  base_unit: string
  quantity_scale: number
  lot_code: string
  external_lot: string | null
  source: string | null
  received_at: string
  mfg_date: string | null
  expiry_date: string | null
  note: string | null
  status: string
  total_quantity: string
  updated_at: string
}

export interface StockItemView {
  id: string
  revision: number
  quantity: string
  quantity_scale: number
  base_unit: string
  part_id: string
  part_internal_code: string
  part_name: string
  lot_id: string
  lot_code: string
  external_lot: string | null
  location_id: string
  location_code: string
  location_name: string
  location_availability: LocationAvailability
  updated_at: string
}

export interface MovementView {
  id: string
  type: string
  delta_qty: string
  before_qty: string
  after_qty: string
  quantity_scale: number
  base_unit: string
  stock_item_id: string
  part_id: string
  part_internal_code: string
  part_name: string
  lot_id: string
  lot_code: string
  location_id: string
  location_code: string
  location_name: string
  location_availability: LocationAvailability
  group_id: string
  reversal_of_id: string | null
  actor_id: string | null
  actor_username: string | null
  reason: string | null
  occurred_at: string
  import_job_id: string | null
  import_row_number: number | null
  project_id: string | null
  project_code: string | null
  project_name: string | null
  bom_version_id: string | null
  bom_version: string | null
  bom_id: string | null
  bom_code: string | null
  bom_name: string | null
  receipt_item_id: string | null
}

export interface ReceiveRequest {
  part_id: string
  location_id: string
  lot_code: string
  quantity: string
  external_lot?: string | null
  source?: string | null
  received_at?: string | null
  mfg_date?: string | null
  expiry_date?: string | null
  note?: string | null
  reason?: string | null
}

export interface IssueRequest {
  stock_item_id: string
  quantity: string
  reason?: string | null
  project_id?: string | null
  bom_version_id?: string | null
}

export interface TransferRequest {
  stock_item_id: string
  location_id: string
  quantity: string
  reason?: string | null
}

export interface AdjustRequest {
  stock_item_id: string
  counted_quantity: string
  expected_revision: number
  reason?: string | null
}

export interface ReverseRequest {
  movement_id: string
  reason: string
}

export interface ReceiveResponse {
  stock_item: StockItemView
  lot: LotView
  movement: MovementView
}

export interface IssueResponse {
  stock_item: StockItemView
  movement: MovementView
}

export interface TransferResponse {
  source: StockItemView
  target: StockItemView
  movements: MovementView[]
}

export interface AdjustResponse {
  changed: boolean
  stock_item: StockItemView
  movement: MovementView | null
}

export interface ReverseResponse {
  movements: MovementView[]
}

// ---------------------------------------------------------------- attachments
export interface AttachmentView {
  id: string
  part_id: string
  kind: string
  title: string
  url: string | null
  filename: string | null
  mime: string | null
  size_bytes: number | null
  sha256: string | null
  state: string
  previewable: boolean
  doc_type: string | null
  note: string | null
  created_by: string
  created_by_username: string | null
  created_at: string
  updated_at: string
}

// ---------------------------------------------------------------- imports
export interface ImportOptions {
  field_mapping: Record<string, string>
  mode: ImportMode
  match_field: ImportMatchField
  update_fields: string[]
  bom_version_id?: string | null
  bom_strategy?: BomImportStrategy
  template_id?: string | null
  sheet_name?: string | null
  encoding?: ImportEncoding
}

export interface ImportRowView {
  row_number: number
  action: 'create' | 'update' | 'error'
  can_commit: boolean
  errors: string[]
  warnings: string[]
  data: Record<string, unknown>
}

export interface ImportPreviewResponse {
  job_id: string
  import_type: ImportType
  columns: string[]
  field_mapping: Record<string, string>
  unmapped_columns: string[]
  required_fields: string[]
  mode: ImportMode
  match_field: ImportMatchField
  update_fields: string[]
  total_rows: number
  valid_rows: number
  invalid_rows: number
  duplicate_file_warning: boolean
  rows: ImportRowView[]
  available_sheets: string[]
  selected_sheet: string | null
  template_id: string | null
  template_name: string | null
  matched_rows: number
  unmatched_rows: number
  conflict_rows: number
  error_rows: number
  bom_diff: BomImportDiffView | null
}

export interface BomImportExistingItemView {
  item_id: string
  designators: string | null
  part_id: string | null
  part_internal_code: string | null
  quantity: string
  unit: string
  dnp: boolean
  enabled: boolean
  note: string | null
}

export interface BomImportDiffView {
  strategy: BomImportStrategy
  creates: number
  updates: number
  deletes: number
  unchanged: number
  conflicts: number
  errors: number
  removed_items: BomImportExistingItemView[]
  unchanged_items: BomImportExistingItemView[]
}

export interface ImportTemplateCreate {
  name: string
  description?: string | null
  field_mapping: Record<string, string>
}

export interface ImportTemplateView {
  id: string
  import_type: ImportType
  name: string
  description: string | null
  mapping: Record<string, string>
  builtin: boolean
  created_by: string | null
  created_at: string | null
  updated_at: string | null
}

export interface ImportCommitRequest {
  selected_rows: number[] | null
}

export interface ImportRowResult {
  row_number: number
  status: 'created' | 'updated' | 'failed'
  ref_id: string | null
  message: string | null
}

export interface ImportCommitResponse {
  job_id: string
  import_type: ImportType
  status: 'committed' | 'failed'
  applied_rows: number
  failed_rows: number
  deleted_rows: number
  rows: ImportRowResult[]
}

export interface ImportJobView {
  id: string
  type: ImportType
  status: string
  source_hash: string
  original_filename: string
  policy_json: Record<string, unknown>
  result_json: Record<string, unknown> | null
  actor_id: string
  created_at: string
  updated_at: string
  committed_at: string | null
}

// ---------------------------------------------------------------- dashboard
export interface StockByUnit {
  unit: string
  available: string
  physical: string
}

export interface DashboardView {
  generated_at: string
  active_part_count: number
  active_category_count: number
  active_location_count: number
  active_project_count: number
  stock_by_unit: StockByUnit[]
  in_transit_by_unit: InTransitByUnit[]
  pending_bom_item_count: number
  open_purchase_request_count: number
  awaiting_receipt_order_count: number
  awaiting_receipt_orders: PurchaseOrderSummary[]
  low_stock_items: PartRead[]
  out_of_stock_items: PartRead[]
  recent_movements: MovementView[]
}

export interface InTransitByUnit {
  unit: string
  quantity: string
}

// ---------------------------------------------------------------- projects & BOMs
export type ProjectStatus = 'active' | 'archived'
export type BomVersionState = 'draft' | 'released' | 'archived'
export type ShortageBasis = 'realtime' | 'projected'

export interface ProjectCreate {
  code: string
  name: string
  description?: string | null
  owner_id?: string | null
  external_url?: string | null
  code_url?: string | null
  eda_url?: string | null
}

export interface ProjectUpdate {
  code?: string
  name?: string
  description?: string | null
  owner_id?: string | null
  external_url?: string | null
  code_url?: string | null
  eda_url?: string | null
}

export interface ProjectOwnerOptionView {
  id: string
  username: string
  display_name: string
}

export interface ProjectView {
  id: string
  code: string
  name: string
  description: string | null
  status: ProjectStatus
  owner_id: string | null
  owner_username: string | null
  owner_display_name: string | null
  external_url: string | null
  code_url: string | null
  eda_url: string | null
  bom_count: number
  created_at: string
  updated_at: string
}

export type BomType = 'pcb' | 'board' | 'module' | 'system' | 'generic'
export type BomStatus = 'active' | 'archived'

export interface BomCreate {
  code: string
  name: string
  description?: string | null
  bom_type?: BomType
  design_revision?: string | null
  pcb_revision?: string | null
  git_url?: string | null
  eda_url?: string | null
  doc_url?: string | null
  maintainer_id?: string | null
}

export interface BomUpdate {
  code?: string
  name?: string
  description?: string | null
  bom_type?: BomType | null
  design_revision?: string | null
  pcb_revision?: string | null
  git_url?: string | null
  eda_url?: string | null
  doc_url?: string | null
  maintainer_id?: string | null
}

export interface BomCopyRequest {
  project_id: string
  code: string
  name: string
  source_version_id?: string | null
  version: string
  note?: string | null
  description?: string | null
  bom_type?: BomType | null
  design_revision?: string | null
  pcb_revision?: string | null
  git_url?: string | null
  eda_url?: string | null
  doc_url?: string | null
  maintainer_id?: string | null
  version_design_revision?: string | null
  version_doc_url?: string | null
}

export interface BomVersionCreate {
  version: string
  copy_from_version_id?: string | null
  note?: string | null
  previous_version_id?: string | null
  design_revision?: string | null
  doc_url?: string | null
}

export interface BomVersionUpdate {
  version?: string
  note?: string | null
  design_revision?: string | null
  doc_url?: string | null
  expected_revision?: number | null
}

export interface BomVersionSummary {
  id: string
  bom_id: string
  version: string
  state: BomVersionState
  created_by: string
  created_by_username: string
  released_by: string | null
  released_by_username: string | null
  released_at: string | null
  archived_at: string | null
  note: string | null
  previous_version_id: string | null
  previous_version: string | null
  design_revision: string | null
  doc_url: string | null
  revision: number
  item_count: number
  created_at: string
  updated_at: string
}

export interface BomView {
  id: string
  project_id: string
  project_code: string
  project_name: string
  code: string
  name: string
  description: string | null
  bom_type: BomType
  design_revision: string | null
  pcb_revision: string | null
  git_url: string | null
  eda_url: string | null
  doc_url: string | null
  maintainer_id: string | null
  maintainer_username: string | null
  created_by: string | null
  created_by_username: string | null
  status: BomStatus
  current_version_id: string | null
  current_version: string | null
  version_count: number
  subassembly_count: number
  parent_reference_count: number
  versions: BomVersionSummary[]
  created_at: string
  updated_at: string
}

export interface ProjectDetail extends ProjectView {
  boms: BomView[]
}

export interface PartReferenceView {
  id: string
  internal_code: string
  name: string
  manufacturer_id: string | null
  manufacturer_name: string | null
  mpn: string | null
  package: string | null
  base_unit: string
  quantity_scale: number
  status: string
}

export interface BomSnapshotPart {
  id: string
  internal_code: string
  name: string
  category_id: string
  category_name: string
  manufacturer_id: string | null
  manufacturer_name: string | null
  mpn: string | null
  package: string | null
  description: string | null
  base_unit: string
  quantity_scale: number
  status: string
  tags: string[]
}

export interface BomSnapshotParameter {
  definition_id: string
  key: string
  label: string
  data_type: string
  unit_family: string | null
  base_unit: string | null
  scale: number | null
  value: string | boolean | null
  value_unit: string | null
  inherited: boolean
  source_category_name: string
}

export interface BomItemSnapshot {
  captured_at: string
  part: BomSnapshotPart
  parameters: BomSnapshotParameter[]
}

export interface BomItemCreate {
  part_id?: string | null
  designators?: string | null
  quantity: string
  quantity_scale?: number | null
  unit?: string | null
  raw_internal_code?: string | null
  raw_manufacturer?: string | null
  raw_mpn?: string | null
  raw_name?: string | null
  raw_package?: string | null
  raw_description?: string | null
  raw_supplier?: string | null
  raw_supplier_sku?: string | null
  note?: string | null
  source?: string | null
  line_no?: number | null
  sort_order?: number | null
  dnp?: boolean
  enabled?: boolean
  child_bom_version_id?: string | null
  expected_revision?: number | null
}

export interface BomItemUpdate {
  part_id?: string | null
  designators?: string | null
  quantity?: string
  quantity_scale?: number | null
  unit?: string | null
  raw_internal_code?: string | null
  raw_manufacturer?: string | null
  raw_mpn?: string | null
  raw_name?: string | null
  raw_package?: string | null
  raw_description?: string | null
  raw_supplier?: string | null
  raw_supplier_sku?: string | null
  note?: string | null
  source?: string | null
  line_no?: number | null
  sort_order?: number | null
  dnp?: boolean | null
  enabled?: boolean | null
  child_bom_version_id?: string | null
  expected_revision?: number | null
}

export interface BomChildVersionRef {
  bom_version_id: string
  bom_id: string
  bom_code: string
  bom_name: string
  project_id: string
  project_code: string
  project_name: string
  version: string
  state: BomVersionState
}

export interface BomSubassemblySnapshot {
  captured_at: string
  child_project_id: string
  child_project_code: string
  child_project_name: string
  child_bom_id: string
  child_bom_code: string
  child_bom_name: string
  child_bom_version_id: string
  version: string
  state: string
  item_count: number
}

export interface BomItemView {
  id: string
  bom_version_id: string
  sort_order: number
  designators: string | null
  quantity: string
  quantity_scale: number
  unit: string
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
  origin_item_id: string | null
  designator_list: string[]
  designator_count: number
  child_bom_version_id: string | null
  child_version: BomChildVersionRef | null
  part: PartReferenceView | null
  candidates: PartReferenceView[]
  snapshot: BomItemSnapshot | null
  child_snapshot: BomSubassemblySnapshot | null
  warnings: string[]
  created_at: string
  updated_at: string
}

export interface BomVersionDetail {
  id: string
  bom_id: string
  project_id: string
  project_code: string
  project_name: string
  bom_code: string
  bom_name: string
  version: string
  state: BomVersionState
  created_by: string
  created_by_username: string
  released_by: string | null
  released_by_username: string | null
  released_at: string | null
  archived_at: string | null
  note: string | null
  previous_version_id: string | null
  previous_version: string | null
  design_revision: string | null
  doc_url: string | null
  revision: number
  items: BomItemView[]
  created_at: string
  updated_at: string
}

export interface BomItemBatchUpdate extends BomItemUpdate {
  item_id: string
}

export interface BomItemBatchRequest {
  creates?: BomItemCreate[]
  updates?: BomItemBatchUpdate[]
  deletes?: string[]
  expected_revision?: number | null
}

export interface BomItemBatchResult {
  created: number
  updated: number
  deleted: number
  version: BomVersionDetail
}

export interface BomVersionDiffSummary {
  added: number
  removed: number
  changed: number
  unchanged: number
}

export interface BomVersionDiffChange {
  change_type: 'added' | 'removed' | 'changed'
  changed_fields: string[]
  base: BomItemView | null
  other: BomItemView | null
}

export interface BomDiffParentReferenceView {
  parent_bom_version_id: string
  parent_bom_version: string
  parent_bom_state: BomVersionState
  parent_bom_id: string
  parent_bom_code: string
  parent_bom_name: string
  project_id: string
  project_code: string
  project_name: string
  bom_item_id: string
  designators: string | null
  quantity: string
  quantity_scale: number
  unit: string
  dnp: boolean
  enabled: boolean
  referenced_version_id: string
  referenced_version: string
}

export interface BomDiffPurchaseRequestView {
  request_id: string
  part_id: string
  part_internal_code: string
  part_name: string
  state: string
  source_type: string
  project_id: string | null
  project_code: string | null
  bom_version_id: string | null
  bom_version: string | null
  planned_quantity: number | null
  basis: string | null
  requested_qty: string
  allocated_qty: string
  remaining_qty: string
}

export interface BomDiffImpactPartView {
  part_id: string
  internal_code: string
  name: string
  manufacturer_name: string | null
  mpn: string | null
  package: string | null
  base_unit: string
  quantity_scale: number
  change: 'added' | 'removed' | 'changed' | 'unchanged'
  base_per_unit_quantity: string
  other_per_unit_quantity: string
  base_requirement: string
  other_requirement: string
  delta_requirement: string
  available_stock: string
  in_transit: string
  base_realtime_shortage: string
  other_realtime_shortage: string
  base_projected_shortage: string
  other_projected_shortage: string
  new_shortage: boolean
}

export interface BomVersionDiffImpactView {
  planned_quantity: number
  calculated_at: string
  parts: BomDiffImpactPartView[]
  new_shortage_part_ids: string[]
  parent_references: BomDiffParentReferenceView[]
  purchase_requests: BomDiffPurchaseRequestView[]
  base_pending_count: number
  other_pending_count: number
  base_excluded_count: number
  other_excluded_count: number
}

export interface BomVersionDiffView {
  base_version_id: string
  base_version: string
  other_version_id: string
  other_version: string
  bom_id: string
  bom_code: string
  bom_name: string
  project_id: string
  project_code: string
  project_name: string
  base_bom_id: string
  base_bom_code: string
  base_bom_name: string
  base_project_id: string
  base_project_code: string
  base_project_name: string
  other_bom_id: string
  other_bom_code: string
  other_bom_name: string
  other_project_id: string
  other_project_code: string
  other_project_name: string
  planned_quantity: number
  compared_at: string
  summary: BomVersionDiffSummary
  changes: BomVersionDiffChange[]
  impact: BomVersionDiffImpactView | null
}

export interface BomPathStepView {
  project_id: string
  project_code: string
  project_name: string
  bom_id: string
  bom_code: string
  bom_name: string
  bom_version_id: string
  version: string
  state: BomVersionState
  bom_item_id: string
  designators: string | null
  quantity: string
  quantity_scale: number
  unit: string
  dnp: boolean
  enabled: boolean
  child_bom_version_id: string | null
}

export interface ShortageSourceView {
  path: BomPathStepView[]
  level: number
  leaf_bom_item_id: string
  root_multiplier: string
  per_unit_quantity: string
}

export interface ShortageExcludedItemView {
  bom_item_id: string
  sort_order: number
  designators: string | null
  quantity: string
  quantity_scale: number
  unit: string
  raw_internal_code: string | null
  raw_manufacturer: string | null
  raw_mpn: string | null
  raw_name: string | null
  raw_package: string | null
  part_id: string | null
  part_internal_code: string | null
  part_name: string | null
  reason: string
  message: string
  path: BomPathStepView[]
}

export interface WhereUsedView {
  part_id: string
  internal_code: string
  name: string
  base_unit: string
  quantity_scale: number
  project_id: string
  project_code: string
  project_name: string
  bom_id: string
  bom_code: string
  bom_name: string
  bom_type: BomType
  bom_version_id: string
  version: string
  state: BomVersionState
  is_current_version: boolean
  bom_item_id: string
  designators: string | null
  designator_list: string[]
  quantity: string
  unit: string
  dnp: boolean
  enabled: boolean
  direct: boolean
  level: number
  per_root_quantity: string | null
  quantity_issue: string | null
  path: BomPathStepView[]
}

export interface StockLocationQuantityView {
  location_id: string
  location_code: string
  location_name: string
  availability: string
  quantity: string
}

export interface StockLotQuantityView {
  lot_id: string
  lot_code: string
  external_lot: string | null
  location_id: string
  location_code: string
  location_name: string
  availability: string
  quantity: string
}

export interface ShortagePartView {
  part_id: string
  internal_code: string
  name: string
  manufacturer_name: string | null
  mpn: string | null
  package: string | null
  base_unit: string
  quantity_scale: number
  per_unit_quantity: string
  requirement: string
  physical_stock: string
  available_stock: string
  in_transit: string
  realtime_shortage: string
  projected_shortage: string
  stock_locations: StockLocationQuantityView[]
  stock_lots: StockLotQuantityView[]
  bom_item_ids: string[]
  designators: string[]
  sources: ShortageSourceView[]
}

export interface ShortagePendingItemView {
  bom_item_id: string
  sort_order: number
  designators: string | null
  quantity: string
  quantity_scale: number
  unit: string
  raw_internal_code: string | null
  raw_manufacturer: string | null
  raw_mpn: string | null
  raw_name: string | null
  raw_package: string | null
  part_id: string | null
  part_internal_code: string | null
  part_name: string | null
  part_base_unit: string | null
  part_quantity_scale: number | null
  reason: string
  message: string
  path: BomPathStepView[]
}

export interface ShortageView {
  bom_version_id: string
  bom_id: string
  project_id: string
  project_code: string
  project_name: string
  bom_code: string
  bom_name: string
  version: string
  state: BomVersionState
  planned_quantity: number
  calculated_at: string
  is_multi_level: boolean
  ready_now: boolean
  ready_projected: boolean
  parts: ShortagePartView[]
  pending: ShortagePendingItemView[]
  excluded: ShortageExcludedItemView[]
}

export interface ShortageConversionItem {
  part_id: string
  quantity: string
}

export interface ShortageConversionRequest {
  planned_quantity: number
  basis: ShortageBasis
  items?: ShortageConversionItem[] | null
  notes?: string | null
}

export interface BomVersionConversionCreatedItem {
  purchase_request_id: string
  part_id: string
  requested_qty: string
}

export interface ShortageConversionResult {
  planned_quantity: number
  basis: ShortageBasis
  created: BomVersionConversionCreatedItem[]
}

export interface BomValidationIssueView {
  severity: 'error' | 'warning'
  code: string
  message: string
  bom_item_id: string | null
  designators: string | null
  details: Record<string, unknown>
}

export interface BomVersionValidationView {
  bom_version_id: string
  state: BomVersionState
  ok: boolean
  checked_at: string
  errors: BomValidationIssueView[]
  warnings: BomValidationIssueView[]
}

export interface BomTreeItemView {
  id: string
  sort_order: number
  designators: string | null
  designator_list: string[]
  designator_count: number
  dnp: boolean
  enabled: boolean
  note: string | null
  quantity: string
  quantity_scale: number
  unit: string
  raw_internal_code: string | null
  raw_manufacturer: string | null
  raw_mpn: string | null
  raw_name: string | null
  raw_package: string | null
  raw_description: string | null
  raw_supplier: string | null
  raw_supplier_sku: string | null
  part: PartReferenceView | null
  child_version: BomChildVersionRef | null
  root_multiplier: string
  per_root_quantity: string | null
  unit_issue: string | null
  warnings: string[]
  child: BomTreeNodeView | null
}

export interface BomTreeNodeView {
  bom_version_id: string
  bom_id: string
  bom_code: string
  bom_name: string
  bom_type: BomType
  project_id: string
  project_code: string
  project_name: string
  version: string
  state: BomVersionState
  depth: number
  items: BomTreeItemView[]
}

export interface BomTreeIssueView {
  code: string
  message: string
  bom_version_id: string | null
  path: BomPathStepView[]
}

export interface BomTreeView {
  root: BomTreeNodeView
  planned_quantity: number | null
  node_count: number
  max_depth: number
  truncated: boolean
  issues: BomTreeIssueView[]
  calculated_at: string
}

export interface SubBomUsageView {
  target_bom_id: string
  target_bom_code: string
  target_bom_name: string
  target_version_id: string | null
  target_version: string | null
  referenced_version_id: string
  referenced_version: string
  latest_version_id: string | null
  latest_version: string | null
  outdated: boolean
  project_id: string
  project_code: string
  project_name: string
  bom_id: string
  bom_code: string
  bom_name: string
  bom_type: BomType
  bom_version_id: string
  version: string
  state: BomVersionState
  bom_item_id: string
  designators: string | null
  quantity: string
  quantity_scale: number
  unit: string
  dnp: boolean
  enabled: boolean
  direct: boolean
  level: number
  path: BomPathStepView[]
}

export interface SubassemblyUpgradeCandidateView {
  bom_version_id: string
  version: string
  state: BomVersionState
  created_at: string
  released_at: string | null
  diff_summary: BomVersionDiffSummary
}

export interface SubassemblyUpgradeView {
  bom_item_id: string
  designators: string | null
  quantity: string
  quantity_scale: number
  unit: string
  dnp: boolean
  enabled: boolean
  current_child: BomChildVersionRef
  candidates: SubassemblyUpgradeCandidateView[]
}

export interface BomPlanRootInput {
  bom_version_id: string
  planned_quantity: number
}

export interface BomPlanRequest {
  roots: BomPlanRootInput[]
  confirm_overlap?: boolean
}

export interface BomPlanConversionRequest extends BomPlanRequest {
  basis: ShortageBasis
  items?: ShortageConversionItem[] | null
  notes?: string | null
}

export interface BomPlanRootView {
  bom_version_id: string
  bom_id: string
  bom_code: string
  bom_name: string
  project_id: string
  project_code: string
  project_name: string
  version: string
  state: BomVersionState
  planned_quantity: number
}

export interface BomPlanOverlapWarningView {
  root_bom_version_id: string
  other_root_bom_version_id: string
  root_label: string
  other_root_label: string
  relationship: 'same_version' | 'ancestor' | 'descendant'
  message: string
}

export interface BomPlanRootRequirementView {
  bom_version_id: string
  requirement: string
}

export interface BomPlanPartView {
  part_id: string
  internal_code: string
  name: string
  manufacturer_name: string | null
  mpn: string | null
  package: string | null
  base_unit: string
  quantity_scale: number
  requirement: string
  physical_stock: string
  available_stock: string
  in_transit: string
  realtime_shortage: string
  projected_shortage: string
  stock_locations: StockLocationQuantityView[]
  stock_lots: StockLotQuantityView[]
  bom_item_ids: string[]
  designators: string[]
  sources: ShortageSourceView[]
  root_requirements: BomPlanRootRequirementView[]
}

export interface BomPlanAnalysisView {
  calculated_at: string
  roots: BomPlanRootView[]
  parts: BomPlanPartView[]
  pending: ShortagePendingItemView[]
  excluded: ShortageExcludedItemView[]
  overlap_warnings: BomPlanOverlapWarningView[]
  is_multi_level: boolean
  ready_now: boolean
  ready_projected: boolean
}

export interface BomPlanConversionResult {
  basis: ShortageBasis
  roots: BomPlanRootView[]
  created: BomVersionConversionCreatedItem[]
}

export interface AiBomSummaryResponse {
  job_id: string
  summary: string
  key_changes: string[]
  risks: string[]
  caveats: string[]
  missing_information: string[]
}

export interface BomImportCandidateView {
  part_id: string
  internal_code: string
  name: string
  manufacturer_name: string | null
  mpn: string | null
  package: string | null
  base_unit: string
  status: string
}

// ---------------------------------------------------------------- purchase
export type PurchaseRequestSourceType = 'manual' | 'shortage' | 'low_stock'
export type PurchaseRequestState = 'open' | 'confirmed' | 'cancelled'
export type PurchaseOrderState =
  | 'draft'
  | 'ordered'
  | 'partially_received'
  | 'received'
  | 'cancelled'
  | 'closed_partial'
export type ReceiptDisposition = 'qualified' | 'quarantine' | 'rejected'

export interface PurchaseRequestCreate {
  part_id: string
  quantity: string
  notes?: string | null
}

export interface PurchaseRequestUpdate {
  quantity?: string
  notes?: string | null
}

export interface PurchaseRequestView {
  id: string
  part_id: string
  part_internal_code: string
  part_name: string
  part_base_unit: string
  part_quantity_scale: number
  source_type: PurchaseRequestSourceType
  state: PurchaseRequestState
  project_id: string | null
  project_code: string | null
  project_name: string | null
  bom_version_id: string | null
  bom_version: string | null
  bom_code: string | null
  bom_name: string | null
  planned_quantity: number | null
  basis: ShortageBasis | null
  source_demand_qty: string
  requested_qty: string
  allocated_qty: string
  remaining_qty: string
  source_ref: Record<string, unknown> | null
  notes: string | null
  confirmed_at: string | null
  cancelled_at: string | null
  created_at: string
  updated_at: string
}

export interface PurchaseRequestAllocationView {
  id: string
  purchase_order_id: string
  order_no: string | null
  supplier_id: string
  supplier_name: string
  purchase_item_id: string
  order_state: PurchaseOrderState
  allocated_qty: string
  created_at: string
}

export interface PurchaseRequestDetail extends PurchaseRequestView {
  allocations: PurchaseRequestAllocationView[]
}

export interface PurchaseMergeRequest {
  request_ids: string[]
  basis: ShortageBasis
}

export interface PurchaseMergeAllocationView {
  purchase_request_id: string
  quantity: string
}

export interface PurchaseMergeSourceView {
  request_id: string
  source_type: PurchaseRequestSourceType
  state: PurchaseRequestState
  project_id: string | null
  project_code: string | null
  project_name: string | null
  bom_version_id: string | null
  bom_version: string | null
  bom_code: string | null
  bom_name: string | null
  planned_quantity: number | null
  basis: ShortageBasis | null
  requested_qty: string
  allocated_qty: string
  remaining_qty: string
  source_demand_qty: string
}

export interface PurchaseMergePartView {
  part_id: string
  part_internal_code: string
  part_name: string
  part_manufacturer_name: string | null
  part_mpn: string | null
  part_package: string | null
  part_base_unit: string
  part_quantity_scale: number
  part_status: string
  source_demand_qty: string
  before_qty: string
  after_qty: string
  realtime_shortage: string
  projected_shortage: string
  available_qty: string
  in_transit_qty: string
  order_qty: string
  uncovered_qty: string
  sources: PurchaseMergeSourceView[]
  allocations: PurchaseMergeAllocationView[]
}

export interface PurchaseMergePreview {
  request_ids: string[]
  basis: ShortageBasis
  calculated_at: string
  parts: PurchaseMergePartView[]
}

export interface LowStockGenerateRequest {
  part_ids?: string[] | null
  notes?: string | null
}

export interface LowStockSkippedView {
  part_id: string
  internal_code: string | null
  reason: string
  message: string
}

export interface LowStockGenerationResult {
  created: PurchaseRequestView[]
  skipped: LowStockSkippedView[]
}

export interface PurchaseOrderItemInput {
  part_id: string
  quantity: string
  supplier_part_id?: string | null
  url?: string | null
}

export interface PurchaseOrderCreate {
  supplier_id: string
  order_no?: string | null
  notes?: string | null
  items: PurchaseOrderItemInput[]
}

export interface PurchaseOrderDraftUpdate {
  supplier_id?: string
  order_no?: string | null
  notes?: string | null
  items?: PurchaseOrderItemInput[]
}

export interface PurchaseOrderConfirm {
  ordered_at?: string | null
}

export interface PurchaseOrderAdjustItem {
  purchase_item_id: string
  quantity: string
}

export interface PurchaseOrderAdjust {
  items: PurchaseOrderAdjustItem[]
  reason: string
}

export interface PurchaseOrderChannelSelection {
  part_id: string
  supplier_part_id?: string | null
  url?: string | null
}

export interface PurchaseOrderFromRequestsCreate {
  supplier_id: string
  order_no?: string | null
  ordered_at?: string | null
  notes?: string | null
  request_ids: string[]
  basis: ShortageBasis
  channels?: PurchaseOrderChannelSelection[]
}

export interface PurchaseAllocationView {
  id: string
  purchase_request_id: string
  allocated_qty: string
  source_type: PurchaseRequestSourceType
  project_code: string | null
  bom_version: string | null
}

export interface PurchaseOrderItemView {
  id: string
  part_id: string
  part_internal_code: string
  part_name: string
  part_manufacturer_name: string | null
  part_mpn: string | null
  part_package: string | null
  part_base_unit: string
  part_quantity_scale: number
  supplier_part_id: string | null
  supplier_sku: string | null
  url: string | null
  qty_ordered: string
  qty_received: string
  qty_cancelled: string
  qty_pending: string
  sort_order: number
  allocations: PurchaseAllocationView[]
  created_at: string
  updated_at: string
}

export interface ReceiptItemView {
  id: string
  purchase_item_id: string
  part_id: string
  part_internal_code: string
  part_name: string
  disposition: ReceiptDisposition
  quantity: string
  unit: string
  reason: string | null
  lot_id: string | null
  lot_code: string | null
  location_id: string | null
  location_code: string | null
  location_name: string | null
  created_at: string
}

export interface ReceiptView {
  id: string
  purchase_order_id: string
  state: string
  confirmed_by: string
  confirmed_by_username: string
  confirmed_at: string
  notes: string | null
  items: ReceiptItemView[]
  created_at: string
}

export interface PurchaseOrderSummary {
  id: string
  supplier_id: string
  supplier_name: string
  order_no: string | null
  state: PurchaseOrderState
  ordered_at: string | null
  closed_at: string | null
  cancelled_at: string | null
  notes: string | null
  item_count: number
  created_at: string
  updated_at: string
}

export interface PurchaseOrderDetail extends PurchaseOrderSummary {
  items: PurchaseOrderItemView[]
  receipts: ReceiptView[]
}

export interface PurchaseReceiptItemInput {
  purchase_item_id: string
  disposition: ReceiptDisposition
  quantity: string
  location_id?: string | null
  lot_code?: string | null
  external_lot?: string | null
  mfg_date?: string | null
  expiry_date?: string | null
  reason?: string | null
}

export interface PurchaseReceiptCreate {
  items: PurchaseReceiptItemInput[]
  notes?: string | null
}

export interface PurchaseReceiptResult {
  receipt: ReceiptView
  order: PurchaseOrderDetail
}

export interface ApiErrorBody {
  code: string
  message: string
  details: unknown
  request_id: string | null
}

// ---------------------------------------------------------------- API tokens
export type ApiTokenStatus = 'active' | 'expired' | 'revoked'

export interface ApiTokenView {
  id: string
  user_id: string
  username: string
  name: string
  token_prefix: string
  scopes: string[]
  status: ApiTokenStatus
  expires_at: string | null
  last_used_at: string | null
  revoked_at: string | null
  created_by: string | null
  created_by_username: string | null
  created_at: string
  updated_at: string
}

export interface ApiTokenCreated extends ApiTokenView {
  token: string
  warning: string
}

export interface ApiTokenCreate {
  name: string
  scopes: string[]
  expires_in_days?: number | null
  user_id?: string | null
}

// ---------------------------------------------------------------- external providers
export interface ExternalProviderInfo {
  key: string
  name: string
  description: string
  enabled: boolean
  configured: boolean
  available: boolean
  credential_source: string | null
  required_configuration: string[]
  connect_timeout_seconds: number
  timeout_seconds: number
  rate_limit_per_minute: number
  cache_ttl_seconds: number
  capabilities: string[]
  last_success_at: string | null
  last_error_at: string | null
  last_error_code: string | null
  last_error_message: string | null
}

export interface ExternalProviderConfigUpdate {
  enabled?: boolean
  timeout_seconds?: number
  rate_limit_per_minute?: number
  cache_ttl_seconds?: number
}

export interface ProviderTestResult {
  provider: string
  ok: boolean
  code: string | null
  message: string
  latency_ms: number
  checked_at: string
  candidates_found: number | null
}

export interface CandidateParameter {
  key: string
  label: string
  raw_value: string
  value: string | null
  unit: string | null
  data_type: 'number' | 'text'
}

export interface ExternalCandidate {
  provider: string
  external_id: string
  mpn: string | null
  name: string | null
  manufacturer: string | null
  description: string | null
  package: string | null
  category: string | null
  parameters: CandidateParameter[]
  datasheet_url: string | null
  product_url: string | null
  image_url: string | null
  supplier_sku: string | null
  supplier_skus: string[]
  source: string | null
  queried_at: string
  warnings: string[]
  snapshot_id: string | null
}

export interface ExternalSearchParams {
  provider: string
  mpn?: string
  sku?: string
  keyword?: string
  manufacturer?: string
  page?: number
  page_size?: number
}

export interface ExternalSearchResponse {
  provider: string
  page: number
  page_size: number
  total: number | null
  items: ExternalCandidate[]
  queried_at: string
  cached: boolean
}

export type ParameterMappingStatus =
  | 'ready'
  | 'not_mapped'
  | 'unit_unknown'
  | 'unit_incompatible'
  | 'type_mismatch'
  | 'precision_overflow'
  | 'value_not_allowed'
  | 'empty_external_value'

export interface ParameterMapping {
  candidate_index: number
  candidate_key: string
  candidate_label: string
  raw_value: string
  external_value: string | null
  external_unit: string | null
  external_data_type: string
  definition_id: string | null
  definition_key: string | null
  definition_label: string | null
  local_data_type: string | null
  local_value: string | null
  local_unit: string | null
  status: ParameterMappingStatus
  selectable: boolean
  converted_value: string | null
  unit: string | null
  equal: boolean | null
  reason: string | null
}

export interface ExternalMapResponse {
  snapshot_id: string
  provider: string
  external_id: string
  category_id: string
  parameters: ParameterMapping[]
}

export interface ExternalMapRequest {
  snapshot_id: string
  category_id: string
}

export interface ExternalCompareRequest {
  part_id: string
  snapshot_id: string
}

export interface CompareField {
  field: 'name' | 'manufacturer' | 'mpn' | 'package' | 'description'
  label: string
  local_value: string | null
  external_value: string | null
  different: boolean
  selectable: boolean
  requires_explicit_confirmation: boolean
  external_blank: boolean
  reason: string | null
}

export interface ExternalCompareResponse {
  part_id: string
  snapshot_id: string
  provider: string
  external_id: string
  source_url: string | null
  queried_at: string
  revision: number
  fields: CompareField[]
  parameters: ParameterMapping[]
  duplicate_candidates: DuplicateCandidateView[]
  candidate: ExternalCandidate
  suggested_manufacturer_id: string | null
}

export interface ExternalApplyRequest {
  part_id: string
  snapshot_id: string
  revision: number
  fields: CompareField['field'][]
  parameter_indexes: number[]
  manufacturer_id?: string | null
}

export interface ExternalApplyResponse {
  part: PartDetail
  source: PartExternalSourceView
}

export interface ExternalPartCreateRequest {
  snapshot_id: string
  part: PartCreate
  applied_fields: string[]
}

// ---------------------------------------------------------------- v1.1 AI / webhooks / MCP / comparison
export interface PartAiSourceInput {
  job_id: string
  applied_fields: string[]
}

export interface AiProviderInfo {
  provider: string
  display_name: string
  configured: boolean
  enabled: boolean
  available: boolean
  api_base: string | null
  api_key_configured: boolean
  credential_source: string
  default_model: string | null
  task_models: Record<string, string>
  capabilities: Record<string, boolean>
  data_policy: string
  limits: Record<string, unknown>
  notes: string[]
}

export interface AiProviderConfigUpdate {
  enabled?: boolean
  task_models?: Record<string, string>
  data_policy?: string
}

export interface AiConnectionTestResult {
  ok: boolean
  job_id: string
  code?: string | null
  message?: string | null
  latency_ms?: number | null
  model?: string | null
  usage?: Record<string, number> | null
}

export interface AiJobView {
  id: string
  kind: string
  status: 'queued' | 'running' | 'completed' | 'failed'
  provider: string
  model: string | null
  task: string
  part_id: string | null
  attachment_id: string | null
  error_code: string | null
  error_message: string | null
  usage: Record<string, unknown> | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface AiJobDetail extends AiJobView {
  request_id: string | null
  result: Record<string, unknown> | null
}

export interface AiFieldDiff {
  field: string
  label: string
  local_value: unknown
  candidate_value: unknown
  source: string
  status: string
  note: string | null
}

export interface AiParameterPreview {
  key: string
  label: string
  definition_id: string | null
  matched: boolean
  data_type: string | null
  value: unknown
  unit: string | null
  raw_value: unknown
  raw_unit: string | null
  source: string
  evidence: string | null
  warning: string | null
}

export interface AiPartCandidateResult {
  mode: 'create' | 'update'
  part_id: string | null
  category_id: string | null
  category_name: string | null
  manufacturer_id: string | null
  manufacturer_name: string | null
  base_unit: string | null
  fields: AiFieldDiff[]
  parameters: AiParameterPreview[]
  duplicates: DuplicateCandidateView[]
  sources: Record<string, unknown>[]
  warnings: string[]
  missing_fields: string[]
  ai_model: string
  ai_warnings: string[]
}

export interface AiExtractionCandidateView {
  id: string
  job_id: string
  part_id: string
  attachment_id: string | null
  parameter_definition_id: string | null
  parameter_key: string
  parameter_label: string
  raw_value: string | null
  min_value: string | null
  typ_value: string | null
  max_value: string | null
  raw_unit: string | null
  normalized_value: string | null
  normalized_unit: string | null
  value_kind: 'single' | 'min' | 'typ' | 'max'
  conditions: string | null
  qualification: string | null
  device_variant: string | null
  variant_conflict: boolean
  page: number | null
  evidence: string | null
  status: 'pending' | 'approved' | 'rejected' | 'applied'
  review_note: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  applied_at: string | null
}

export interface AiExtractionCandidateUpdate {
  status?: 'pending' | 'approved' | 'rejected'
  normalized_value?: string | null
  normalized_unit?: string | null
  raw_unit?: string | null
  value_kind?: 'single' | 'min' | 'typ' | 'max'
  parameter_definition_id?: string | null
  variant_confirmed?: boolean
  review_note?: string | null
}

export interface AiSearchResponse {
  job_id: string
  query: string
  target:
    | 'parts'
    | 'projects'
    | 'shortage'
    | 'purchase_orders'
    | 'part_usage'
    | 'bom_diff'
  conditions: Record<string, unknown>
  explanation: string | null
  results: {
    target: string
    items: Record<string, unknown>[]
    total: number
    page: number
    page_size: number
    assumptions: string[]
    resolved: Record<string, unknown>
  }
}

export interface ComparisonCriterion {
  key: string
  min?: string | null
  max?: string | null
  unit?: string | null
}

export interface ComparisonValue {
  value: string | boolean | null
  unit: string | null
  conditions: string | null
  criteria_met: boolean | null
}

export interface ComparisonParameterRow {
  key: string
  label: string
  data_type: string
  unit_family: string | null
  base_unit: string | null
  comparable: boolean
  reason: string | null
  values: Record<string, ComparisonValue>
}

export interface ComparisonPart {
  id: string
  internal_code: string
  name: string
  mpn: string | null
  manufacturer_id: string | null
  manufacturer_name: string | null
  package: string | null
  category_id: string
  category_name: string
  base_unit: string
  quantity_scale: number
  status: string
  available_stock: string
  physical_stock: string
  in_transit: string
  stock_status: string
  datasheet_links: {
    id: string
    title: string
    kind: string
    url: string | null
    filename: string | null
    doc_type: string | null
    previewable: boolean
  }[]
  criteria_results: { key: string; label: string; met: boolean; reason: string | null }[]
  meets_all_criteria: boolean
}

export interface ComparisonResult {
  parts: ComparisonPart[]
  parameters: ComparisonParameterRow[]
  criteria: ComparisonCriterion[]
  package: string | null
  min_available: string | null
  generated_at: string
}

export interface AiCompareSummaryResponse {
  job_id: string
  summary: string
  key_differences: string[]
  caveats: string[]
  missing_information: string[]
}

export interface WebhookFilter {
  category_id?: string | null
  manufacturer_id?: string | null
  part_id?: string | null
  project_id?: string | null
}

export interface WebhookSubscriptionView {
  id: string
  name: string
  url: string
  event_types: string[]
  filter: WebhookFilter
  has_secret: boolean
  timeout_seconds: number
  max_attempts: number
  retry_backoff_seconds: number
  enabled: boolean
  created_by: string | null
  created_by_username: string | null
  created_at: string
  updated_at: string
}

export interface WebhookSubscriptionCreate {
  name: string
  url: string
  event_types: string[]
  filter?: WebhookFilter | null
  secret?: string
  timeout_seconds?: number
  max_attempts?: number
  retry_backoff_seconds?: number
  enabled?: boolean
}

export interface WebhookSubscriptionUpdate {
  name?: string
  url?: string
  event_types?: string[]
  filter?: WebhookFilter | null
  secret?: string
  timeout_seconds?: number
  max_attempts?: number
  retry_backoff_seconds?: number
  enabled?: boolean
}

export interface WebhookSubscriptionCreated extends WebhookSubscriptionView {
  secret: string
  warning: string
}

export interface WebhookSecretRotateResponse {
  subscription: WebhookSubscriptionView
  secret: string
  warning: string
}

export interface WebhookEventTypeView {
  name: string
  description: string
}

export interface WebhookDeliveryView {
  id: string
  event_id: string
  event_type: string
  object_type: string
  object_id: string
  subscription_id: string
  subscription_name: string
  status: string
  attempt_count: number
  last_status_code: number | null
  last_error: string | null
  next_attempt_at: string | null
  last_attempt_at: string | null
  delivered_at: string | null
  created_at: string
  updated_at: string
}

export interface WebhookTestResult {
  ok: boolean
  status_code: number | null
  error: string | null
  latency_ms: number
  event_id: string
  delivery: WebhookDeliveryView
}

export interface McpStatusView {
  enabled: boolean
  environment_default_enabled: boolean
  endpoint: string
  transport: string
  authentication: string
  oauth_note: string
  tools: { name: string; description: string; scope: string; read_only: boolean }[]
  resources: { uri: string; name: string; description: string; scope: string }[]
  prompts: { name: string; description: string }[]
  limits: Record<string, unknown>
  recent_audit: {
    id: string
    actor_id: string | null
    action: string
    target_id: string | null
    result: string
    summary: string | null
    request_id: string | null
    occurred_at: string
  }[]
}

export interface AiPublicInfo {
  provider: string
  configured: boolean
  enabled: boolean
  available: boolean
  capabilities: Record<string, boolean>
  data_policy: string
  limits: Record<string, unknown>
  notes: string[]
}
