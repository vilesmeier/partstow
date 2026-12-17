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
export type ImportType = 'parts' | 'opening_stock'
export type ImportMode = 'create' | 'update'
export type ImportMatchField = 'internal_code' | 'manufacturer_mpn'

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
  stock_by_unit: StockByUnit[]
  low_stock_items: PartRead[]
  out_of_stock_items: PartRead[]
  recent_movements: MovementView[]
}

export interface ApiErrorBody {
  code: string
  message: string
  details: unknown
  request_id: string | null
}
