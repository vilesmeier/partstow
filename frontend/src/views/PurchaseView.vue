<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NAlert,
  NButton,
  NDatePicker,
  NInput,
  NModal,
  NPagination,
  NSelect,
  NTabPane,
  NTabs,
  useDialog,
  useMessage,
} from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import {
  directoryApi,
  exportUrl,
  projectsApi,
  purchaseOrdersApi,
  purchaseRequestsApi,
} from '@/api/endpoints'
import type {
  BomView,
  LowStockGenerationResult,
  ProjectView,
  PurchaseOrderSummary,
  PurchaseRequestDetail,
  PurchaseRequestView,
  SupplierView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import PartSelect from '@/components/PartSelect.vue'
import StatusTag from '@/components/StatusTag.vue'
import MergePreviewModal from '@/components/purchase/MergePreviewModal.vue'
import PurchaseOrderFormModal from '@/components/purchase/PurchaseOrderFormModal.vue'
import { useAuthStore } from '@/stores/auth'
import {
  formatDateTime,
  formatQuantity,
  lowStockSkipReasonLabel,
  shortageBasisLabel,
} from '@/utils/format'
import { isPositiveDecimal } from '@/utils/workflow'

const route = useRoute()
const router = useRouter()
const dialog = useDialog()
const message = useMessage()
const auth = useAuthStore()

const canWrite = computed(() => auth.hasPermission('purchase.write'))
const activeTab = ref<'requests' | 'orders'>('requests')

const projects = ref<ProjectView[]>([])
const suppliers = ref<SupplierView[]>([])
const referenceErrors = reactive({ projects: false, suppliers: false })

const requestStateOptions = [
  { label: '待处理', value: 'open' },
  { label: '已确认', value: 'confirmed' },
  { label: '已取消', value: 'cancelled' },
]
const sourceTypeOptions = [
  { label: '手工', value: 'manual' },
  { label: '缺料', value: 'shortage' },
  { label: '低库存', value: 'low_stock' },
]
const requestSortOptions = [
  { label: '最近创建优先', value: '-created_at' },
  { label: '最早创建优先', value: 'created_at' },
  { label: '最近更新优先', value: '-updated_at' },
  { label: '状态 A→Z', value: 'state' },
  { label: '来源 A→Z', value: 'source_type' },
]
const orderStateOptions = [
  { label: '草稿', value: 'draft' },
  { label: '已下单', value: 'ordered' },
  { label: '部分收货', value: 'partially_received' },
  { label: '已收货', value: 'received' },
  { label: '已取消', value: 'cancelled' },
  { label: '部分关闭', value: 'closed_partial' },
]
const orderSortOptions = [
  { label: '最近创建优先', value: '-created_at' },
  { label: '最早创建优先', value: 'created_at' },
  { label: '下单时间从新到旧', value: '-ordered_at' },
  { label: '下单时间从旧到新', value: 'ordered_at' },
  { label: '订单号 A→Z', value: 'order_no' },
  { label: '订单号 Z→A', value: '-order_no' },
  { label: '状态 A→Z', value: 'state' },
]

// ------------------------------------------------------------------ requests
const requestFilters = reactive({
  q: '',
  state: null as string | null,
  source_type: null as string | null,
  project_id: null as string | null,
  bom_version_id: null as string | null,
  part_id: null as string | null,
  sort: '-created_at',
})
const requests = ref<PurchaseRequestView[]>([])
const requestTotal = ref(0)
const requestPage = ref(1)
const requestPageSize = ref(20)
const requestLoading = ref(false)
const requestError = ref<unknown>(null)
const selectedRequestIds = ref<string[]>([])

const projectFilterBoms = ref<BomView[]>([])
const projectFilterLoading = ref(false)

const projectOptions = computed(() =>
  projects.value.map((project) => ({
    label: `${project.code} · ${project.name}${project.status === 'archived' ? '（已归档）' : ''}`,
    value: project.id,
  })),
)

const requestBomVersionOptions = computed(() => {
  const options: { label: string; value: string }[] = []
  for (const bom of projectFilterBoms.value) {
    for (const version of bom.versions) {
      options.push({
        label: `${bom.code} ${bom.name} · ${version.version}`,
        value: version.id,
      })
    }
  }
  return options
})

const supplierFilterOptions = computed(() =>
  suppliers.value.map((supplier) => ({
    label: supplier.status === 'active' ? supplier.name : `${supplier.name}（已停用）`,
    value: supplier.id,
  })),
)

const requestExportParams = computed(() => ({
  q: requestFilters.q.trim() || undefined,
  state: requestFilters.state ?? undefined,
  source_type: requestFilters.source_type ?? undefined,
  project_id: requestFilters.project_id ?? undefined,
  bom_version_id: requestFilters.bom_version_id ?? undefined,
  part_id: requestFilters.part_id ?? undefined,
}))
const requestCsvHref = computed(() =>
  exportUrl('purchase-requests', { ...requestExportParams.value, format: 'csv' }),
)
const requestXlsxHref = computed(() =>
  exportUrl('purchase-requests', { ...requestExportParams.value, format: 'xlsx' }),
)

// ------------------------------------------------------------------ orders
const orderFilters = reactive({
  q: '',
  state: null as string | null,
  supplier_id: null as string | null,
  part_id: null as string | null,
  orderedRange: null as [number, number] | null,
  sort: '-created_at',
})
const orders = ref<PurchaseOrderSummary[]>([])
const orderTotal = ref(0)
const orderPage = ref(1)
const orderPageSize = ref(20)
const orderLoading = ref(false)
const orderError = ref<unknown>(null)

const orderExportParams = computed(() => {
  const range = orderFilters.orderedRange
  return {
    q: orderFilters.q.trim() || undefined,
    state: orderFilters.state ?? undefined,
    supplier_id: orderFilters.supplier_id ?? undefined,
    part_id: orderFilters.part_id ?? undefined,
    ordered_from: range ? new Date(range[0]).toISOString() : undefined,
    ordered_to: range ? new Date(range[1]).toISOString() : undefined,
  }
})
const orderCsvHref = computed(() =>
  exportUrl('purchase-orders', { ...orderExportParams.value, format: 'csv' }),
)
const orderXlsxHref = computed(() =>
  exportUrl('purchase-orders', { ...orderExportParams.value, format: 'xlsx' }),
)

// ------------------------------------------------------------------ modals
const requestModalOpen = ref(false)
const requestEditing = ref<PurchaseRequestView | null>(null)
const requestFormError = ref<unknown>(null)
const requestSubmitting = ref(false)
const requestForm = reactive<{ part_id: string | null; quantity: string; notes: string }>({
  part_id: null,
  quantity: '',
  notes: '',
})

const requestDetailOpen = ref(false)
const requestDetail = ref<PurchaseRequestDetail | null>(null)
const requestDetailLoading = ref(false)
const requestDetailError = ref<unknown>(null)
let lastRequestQueryId: string | null = null

const lowStockOpen = ref(false)
const lowStockNotes = ref('')
const lowStockError = ref<unknown>(null)
const lowStockSubmitting = ref(false)
const lowStockResult = ref<LowStockGenerationResult | null>(null)

const mergeOpen = ref(false)
const mergeRequestIds = ref<string[]>([])

const orderFormOpen = ref(false)

// ------------------------------------------------------------------ helpers
function sourceRefSummary(request: PurchaseRequestView): string {
  const ref = request.source_ref
  if (!ref) return request.source_type === 'manual' ? '手工创建' : '—'
  if (request.source_type === 'shortage') {
    const parts: string[] = []
    if (request.project_code) {
      parts.push(`${request.project_code} / ${request.bom_code ?? ''} ${request.bom_version ?? ''}`.trim())
    }
    if (request.planned_quantity) parts.push(`计划 ${request.planned_quantity}`)
    if (request.basis) parts.push(`基准 ${request.basis === 'realtime' ? '实时' : '预计'}`)
    const roots = sourceRefRoots(ref)
    if (roots.length) {
      parts.push(
        `根计划 ${roots.length} 个：${roots
          .slice(0, 3)
          .map((root) => `${root.project_code ?? '—'}/${root.bom_code ?? '—'}@${root.version ?? '—'}×${root.planned_quantity ?? '?'}`)
          .join('、')}${roots.length > 3 ? ' 等' : ''}`,
      )
    }
    const bomItems = (ref as { bom_items?: unknown }).bom_items
    if (Array.isArray(bomItems) && bomItems.length) parts.push(`来源明细 ${bomItems.length} 行`)
    if ((ref as { multi_level?: unknown }).multi_level === true) parts.push('多级 BOM')
    return parts.join(' · ') || '缺料申请'
  }
  if (request.source_type === 'low_stock') {
    const minStock = typeof ref.min_stock === 'string' ? ref.min_stock : null
    const available = typeof ref.available_stock === 'string' ? ref.available_stock : null
    return `最低库存 ${minStock ?? '—'} · 生成时可用 ${available ?? '—'}`
  }
  return '—'
}

interface SourceRefStep {
  bom_code?: string
  version?: string
  designators?: string | null
}

interface SourceRefLine {
  bom_code?: string
  bom_version?: string
  designators?: string | null
  level?: number
  per_unit_quantity?: string
  root_multiplier?: string
  path?: SourceRefStep[]
}

interface SourceRefRoot {
  project_code?: string
  bom_code?: string
  version?: string
  planned_quantity?: number
}

function sourceRefRoots(ref: Record<string, unknown>): SourceRefRoot[] {
  const roots = ref.roots
  if (!Array.isArray(roots)) return []
  return roots.filter((root): root is SourceRefRoot => Boolean(root) && typeof root === 'object')
}

function sourceRefLines(ref: Record<string, unknown> | null): SourceRefLine[] {
  if (!ref) return []
  const lines = ref.bom_items
  if (!Array.isArray(lines)) return []
  return lines.filter(
    (line): line is SourceRefLine => Boolean(line) && typeof line === 'object',
  )
}

function sourceRefPath(line: SourceRefLine): string {
  if (!Array.isArray(line.path) || !line.path.length) {
    return line.bom_code ? `${line.bom_code}@${line.bom_version ?? '?'}` : '—'
  }
  return line.path
    .map(
      (step) =>
        `${step.bom_code ?? '?'}@${step.version ?? '?'}[${step.designators || '—'}]`,
    )
    .join(' → ')
}

function pretty(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function getQueryString(key: string): string | null {
  const value = route.query[key]
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

function applyQuery(): void {
  const tab = getQueryString('tab') === 'orders' ? 'orders' : 'requests'
  activeTab.value = tab
  if (tab === 'requests') {
    requestFilters.q = getQueryString('q') ?? ''
    requestFilters.state = getQueryString('state')
    requestFilters.source_type = getQueryString('source_type')
    requestFilters.project_id = getQueryString('project_id')
    requestFilters.bom_version_id = getQueryString('bom_version_id')
    requestFilters.part_id = getQueryString('part_id')
    if (requestFilters.project_id) {
      void loadProjectFilter(requestFilters.project_id, false)
    }
  } else {
    orderFilters.q = getQueryString('q') ?? ''
    orderFilters.state = getQueryString('state')
    orderFilters.supplier_id = getQueryString('supplier_id')
    orderFilters.part_id = getQueryString('part_id')
  }
  const requestId = getQueryString('request_id')
  if (requestId && requestId !== lastRequestQueryId) {
    lastRequestQueryId = requestId
    void openRequestDetail(requestId)
  }
}

async function loadReference(): Promise<void> {
  const [projectResult, supplierResult] = await Promise.allSettled([
    projectsApi.list({ page: 1, page_size: 100, sort: 'code' }),
    directoryApi.listSuppliers({ page: 1, page_size: 100, sort: 'name' }),
  ])
  if (projectResult.status === 'fulfilled') {
    projects.value = projectResult.value.items
    referenceErrors.projects = false
  } else {
    projects.value = []
    referenceErrors.projects = true
  }
  if (supplierResult.status === 'fulfilled') {
    suppliers.value = supplierResult.value.items
    referenceErrors.suppliers = false
  } else {
    suppliers.value = []
    referenceErrors.suppliers = true
  }
}

async function loadProjectFilter(projectId: string | null, resetVersion = true): Promise<void> {
  if (resetVersion) requestFilters.bom_version_id = null
  if (!projectId) {
    projectFilterBoms.value = []
    return
  }
  projectFilterLoading.value = true
  try {
    const detail = await projectsApi.get(projectId)
    if (requestFilters.project_id !== projectId) return
    projectFilterBoms.value = detail.boms
  } catch {
    if (requestFilters.project_id === projectId) projectFilterBoms.value = []
  } finally {
    if (requestFilters.project_id === projectId) projectFilterLoading.value = false
  }
}

function onRequestProjectChange(value: string | null): void {
  requestFilters.project_id = value
  void loadProjectFilter(value, true)
}

// ------------------------------------------------------------------ request loading
async function loadRequests(nextPage = requestPage.value): Promise<void> {
  requestLoading.value = true
  requestError.value = null
  selectedRequestIds.value = []
  try {
    const result = await purchaseRequestsApi.list({
      page: nextPage,
      page_size: requestPageSize.value,
      q: requestFilters.q.trim() || undefined,
      state: requestFilters.state ?? undefined,
      source_type: requestFilters.source_type ?? undefined,
      project_id: requestFilters.project_id ?? undefined,
      bom_version_id: requestFilters.bom_version_id ?? undefined,
      part_id: requestFilters.part_id ?? undefined,
      sort: requestFilters.sort,
    })
    requests.value = result.items
    requestTotal.value = result.total
    requestPage.value = result.page
    if (result.items.length === 0 && result.page > 1 && result.total > 0) {
      await loadRequests(result.pages)
    }
  } catch (err) {
    requestError.value = err
    requests.value = []
    requestTotal.value = 0
  } finally {
    requestLoading.value = false
  }
}

function searchRequests(): void {
  void loadRequests(1)
}

function resetRequestFilters(): void {
  requestFilters.q = ''
  requestFilters.state = null
  requestFilters.source_type = null
  requestFilters.project_id = null
  requestFilters.bom_version_id = null
  requestFilters.part_id = null
  requestFilters.sort = '-created_at'
  projectFilterBoms.value = []
  void loadRequests(1)
}

// ------------------------------------------------------------------ request actions
function openCreateRequest(): void {
  requestEditing.value = null
  requestForm.part_id = null
  requestForm.quantity = ''
  requestForm.notes = ''
  requestFormError.value = null
  requestModalOpen.value = true
}

function openEditRequest(row: PurchaseRequestView): void {
  requestEditing.value = row
  requestForm.part_id = row.part_id
  requestForm.quantity = row.requested_qty
  requestForm.notes = row.notes ?? ''
  requestFormError.value = null
  requestModalOpen.value = true
}

async function saveRequest(): Promise<void> {
  requestFormError.value = null
  if (!requestEditing.value && !requestForm.part_id) {
    message.warning('请选择物料')
    return
  }
  if (!isPositiveDecimal(requestForm.quantity)) {
    message.warning('申请数量须为大于 0 的十进制数')
    return
  }
  requestSubmitting.value = true
  try {
    if (requestEditing.value) {
      await purchaseRequestsApi.update(requestEditing.value.id, {
        quantity: requestForm.quantity.trim(),
        notes: requestForm.notes.trim() || null,
      })
      message.success('采购申请已更新')
    } else {
      await purchaseRequestsApi.create({
        part_id: requestForm.part_id as string,
        quantity: requestForm.quantity.trim(),
        notes: requestForm.notes.trim() || null,
      })
      message.success('采购申请已创建')
    }
    requestModalOpen.value = false
    await loadRequests(requestPage.value)
  } catch (err) {
    requestFormError.value = err
  } finally {
    requestSubmitting.value = false
  }
}

async function refreshAfterRequestChange(id: string): Promise<void> {
  await loadRequests(requestPage.value)
  if (requestDetailOpen.value && requestDetail.value?.id === id) {
    await openRequestDetail(id)
  }
}

function confirmRequest(row: PurchaseRequestView): void {
  dialog.success({
    title: '确认采购申请',
    content: `确认 ${row.part_internal_code} 的采购申请（${row.requested_qty} ${row.part_base_unit}）？确认后可参与合并下单，数量不可再编辑。`,
    positiveText: '确认',
    negativeText: '取消',
    onPositiveClick: async () => {
      requestError.value = null
      try {
        await purchaseRequestsApi.confirm(row.id)
        message.success('采购申请已确认')
        await refreshAfterRequestChange(row.id)
      } catch (err) {
        requestError.value = err
      }
    },
  })
}

function cancelRequest(row: PurchaseRequestView): void {
  dialog.warning({
    title: '取消采购申请',
    content: `取消 ${row.part_internal_code} 的采购申请？取消后状态变为已取消；已分配订单的申请不能取消。缺料来源取消后可按相同项目/版本/计划数量重新生成。`,
    positiveText: '取消申请',
    negativeText: '返回',
    onPositiveClick: async () => {
      requestError.value = null
      try {
        await purchaseRequestsApi.cancel(row.id)
        message.success('采购申请已取消')
        await refreshAfterRequestChange(row.id)
      } catch (err) {
        requestError.value = err
      }
    },
  })
}

async function openRequestDetail(id: string): Promise<void> {
  requestDetailOpen.value = true
  requestDetail.value = null
  requestDetailError.value = null
  requestDetailLoading.value = true
  try {
    requestDetail.value = await purchaseRequestsApi.get(id)
  } catch (err) {
    requestDetailError.value = err
  } finally {
    requestDetailLoading.value = false
  }
}

function closeRequestDetail(): void {
  requestDetailOpen.value = false
  requestDetail.value = null
  if (route.query.request_id) {
    lastRequestQueryId = null
    const query = { ...route.query }
    delete query.request_id
    void router.replace({ query })
  }
}

function toggleRequestSelection(id: string, checked: boolean): void {
  if (checked) {
    if (!selectedRequestIds.value.includes(id)) {
      selectedRequestIds.value = [...selectedRequestIds.value, id]
    }
  } else {
    selectedRequestIds.value = selectedRequestIds.value.filter((value) => value !== id)
  }
}

function selectConfirmedOnPage(): void {
  const ids = requests.value
    .filter((row) => row.state === 'confirmed')
    .map((row) => row.id)
  selectedRequestIds.value = [...new Set([...selectedRequestIds.value, ...ids])]
}

function clearRequestSelection(): void {
  selectedRequestIds.value = []
}

function openMerge(): void {
  if (!selectedRequestIds.value.length) {
    message.warning('请先选择已确认的采购申请')
    return
  }
  mergeRequestIds.value = [...selectedRequestIds.value]
  mergeOpen.value = true
}

function onOrderCreated(orderId: string): void {
  mergeOpen.value = false
  selectedRequestIds.value = []
  message.success('合并采购订单已创建')
  void router.push({ name: 'purchase-order-detail', params: { id: orderId } })
}

function openLowStock(): void {
  lowStockNotes.value = ''
  lowStockError.value = null
  lowStockResult.value = null
  lowStockOpen.value = true
}

async function submitLowStock(): Promise<void> {
  lowStockError.value = null
  lowStockSubmitting.value = true
  try {
    const result = await purchaseRequestsApi.fromLowStock({
      notes: lowStockNotes.value.trim() || null,
    })
    lowStockResult.value = result
    message.success(
      `低库存申请生成完成：新建 ${result.created.length} 条，跳过 ${result.skipped.length} 条`,
    )
    await loadRequests(requestPage.value)
  } catch (err) {
    lowStockError.value = err
  } finally {
    lowStockSubmitting.value = false
  }
}

function openLowStockRequest(id: string): void {
  lowStockOpen.value = false
  void openRequestDetail(id)
}

// ------------------------------------------------------------------ order loading
async function loadOrders(nextPage = orderPage.value): Promise<void> {
  orderLoading.value = true
  orderError.value = null
  try {
    const result = await purchaseOrdersApi.list({
      page: nextPage,
      page_size: orderPageSize.value,
      q: orderFilters.q.trim() || undefined,
      state: orderFilters.state ?? undefined,
      supplier_id: orderFilters.supplier_id ?? undefined,
      part_id: orderFilters.part_id ?? undefined,
      ordered_from: orderFilters.orderedRange
        ? new Date(orderFilters.orderedRange[0]).toISOString()
        : undefined,
      ordered_to: orderFilters.orderedRange
        ? new Date(orderFilters.orderedRange[1]).toISOString()
        : undefined,
      sort: orderFilters.sort,
    })
    orders.value = result.items
    orderTotal.value = result.total
    orderPage.value = result.page
    if (result.items.length === 0 && result.page > 1 && result.total > 0) {
      await loadOrders(result.pages)
    }
  } catch (err) {
    orderError.value = err
    orders.value = []
    orderTotal.value = 0
  } finally {
    orderLoading.value = false
  }
}

function searchOrders(): void {
  void loadOrders(1)
}

function resetOrderFilters(): void {
  orderFilters.q = ''
  orderFilters.state = null
  orderFilters.supplier_id = null
  orderFilters.part_id = null
  orderFilters.orderedRange = null
  orderFilters.sort = '-created_at'
  void loadOrders(1)
}

function openOrderCreate(): void {
  orderFormOpen.value = true
}

function onOrderFormSaved(order: { id: string }): void {
  orderFormOpen.value = false
  void router.push({ name: 'purchase-order-detail', params: { id: order.id } })
}

function switchTab(tab: string): void {
  const next = tab === 'orders' ? 'orders' : 'requests'
  if (next === activeTab.value) return
  activeTab.value = next
  if (next === 'requests') void loadRequests(requestPage.value)
  else void loadOrders(orderPage.value)
}

function reloadActiveTab(): void {
  if (activeTab.value === 'requests') void loadRequests(1)
  else void loadOrders(1)
}

function onRequestPageChange(next: number): void {
  void loadRequests(next)
}
function onRequestPageSizeChange(size: number): void {
  requestPageSize.value = size
  void loadRequests(1)
}
function onOrderPageChange(next: number): void {
  void loadOrders(next)
}
function onOrderPageSizeChange(size: number): void {
  orderPageSize.value = size
  void loadOrders(1)
}

watch(
  () => route.query,
  () => {
    applyQuery()
    reloadActiveTab()
  },
)

onMounted(async () => {
  applyQuery()
  void loadReference()
  if (activeTab.value === 'requests') await loadRequests(1)
  else await loadOrders(1)
})
</script>

<template>
  <div>
    <PageHeader
      title="采购"
      subtitle="采购申请与采购订单：不记录价格、金额或成本；数量使用十进制字符串。"
    >
      <template #extra>
        <NButton size="small" :loading="activeTab === 'requests' ? requestLoading : orderLoading" @click="reloadActiveTab">
          刷新
        </NButton>
      </template>
    </PageHeader>

    <div v-if="!canWrite" class="ps-hint-box" style="margin-bottom: 12px">
      当前账号没有采购写权限（purchase.write），仅可查看采购申请、订单与合并预览；创建、编辑、确认、取消和收货均不可用。
    </div>

    <div class="ps-card">
      <NTabs :value="activeTab" type="line" @update:value="switchTab">
        <NTabPane name="requests" tab="采购申请">
          <div class="ps-filters">
            <div class="ps-field" style="grid-column: span 2">
              <span class="ps-field-label">关键词（物料 / 项目 / 备注）</span>
              <NInput
                v-model:value="requestFilters.q"
                placeholder="输入关键词后回车查询"
                clearable
                @keyup.enter="searchRequests"
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">状态</span>
              <NSelect
                v-model:value="requestFilters.state"
                :options="requestStateOptions"
                placeholder="全部状态"
                clearable
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">来源</span>
              <NSelect
                v-model:value="requestFilters.source_type"
                :options="sourceTypeOptions"
                placeholder="全部来源"
                clearable
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">项目</span>
              <NSelect
                :value="requestFilters.project_id"
                :options="projectOptions"
                :loading="!projects.length && !referenceErrors.projects"
                placeholder="全部项目"
                clearable
                filterable
                @update:value="onRequestProjectChange"
              />
              <span v-if="referenceErrors.projects" class="ps-muted" style="color: var(--ps-warning)">
                项目选项加载失败
              </span>
            </div>
            <div class="ps-field">
              <span class="ps-field-label">BOM 版本（先选项目）</span>
              <NSelect
                v-model:value="requestFilters.bom_version_id"
                :options="requestBomVersionOptions"
                :disabled="!requestFilters.project_id"
                :loading="projectFilterLoading"
                placeholder="全部版本"
                clearable
                filterable
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">物料</span>
              <PartSelect v-model="requestFilters.part_id" placeholder="全部物料" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">排序</span>
              <NSelect v-model:value="requestFilters.sort" :options="requestSortOptions" />
            </div>
          </div>
          <div class="ps-actions" style="margin-top: 12px">
            <NButton type="primary" size="small" :loading="requestLoading" @click="searchRequests">
              查询
            </NButton>
            <NButton size="small" @click="resetRequestFilters">重置</NButton>
            <div class="ps-toolbar-spacer" />
            <NButton
              v-if="canWrite"
              size="small"
              type="primary"
              @click="openCreateRequest"
            >
              新建手工申请
            </NButton>
            <NButton v-if="canWrite" size="small" secondary @click="openLowStock">
              从低库存生成
            </NButton>
            <NButton size="small" tag="a" :href="requestCsvHref" secondary>
              导出 CSV
            </NButton>
            <NButton size="small" tag="a" :href="requestXlsxHref" secondary>
              导出 XLSX
            </NButton>
          </div>
          <div class="ps-row" style="margin-top: 10px">
            <NButton
              v-if="canWrite"
              size="small"
              type="primary"
              secondary
              :disabled="!selectedRequestIds.length"
              @click="openMerge"
            >
              合并预览并下单（{{ selectedRequestIds.length }}）
            </NButton>
            <NButton size="small" :disabled="!canWrite" @click="selectConfirmedOnPage">
              选择本页已确认
            </NButton>
            <NButton size="small" @click="clearRequestSelection">清除选择</NButton>
            <span class="ps-muted">
              仅已确认申请可合并；合并下单会直接生成已下单订单并写入来源分配。
            </span>
          </div>
          <ErrorAlert :error="requestError" title="采购申请操作失败" style="margin-top: 12px" />
          <div class="ps-table-wrap" style="margin-top: 10px">
            <table class="ps-table">
              <thead>
                <tr>
                  <th class="ps-check-cell"></th>
                  <th>来源</th>
                  <th>物料</th>
                  <th class="ps-num">申请 / 已分配 / 剩余</th>
                  <th>状态</th>
                  <th>项目 / BOM / 计划</th>
                  <th>备注 / 来源信息</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in requests" :key="row.id">
                  <td class="ps-check-cell">
                    <input
                      type="checkbox"
                      class="ps-checkbox"
                      :aria-label="`选择采购申请 ${row.part_internal_code}`"
                      :checked="selectedRequestIds.includes(row.id)"
                      :disabled="row.state !== 'confirmed' || !canWrite"
                      @change="toggleRequestSelection(row.id, ($event.target as HTMLInputElement).checked)"
                    />
                  </td>
                  <td><StatusTag kind="requestSource" :value="row.source_type" /></td>
                  <td class="ps-wrap">
                    <RouterLink
                      class="ps-link ps-mono"
                      :to="{ name: 'part-detail', params: { id: row.part_id } }"
                    >
                      {{ row.part_internal_code }}
                    </RouterLink>
                    <div>{{ row.part_name }}</div>
                    <div class="ps-muted">单位 {{ row.part_base_unit }}</div>
                  </td>
                  <td class="ps-num">
                    <div>{{ formatQuantity(row.requested_qty, row.part_base_unit) }}</div>
                    <div class="ps-muted">已分配 {{ row.allocated_qty }}</div>
                    <div class="ps-muted">剩余 {{ row.remaining_qty }}</div>
                    <div v-if="row.source_demand_qty !== row.requested_qty" class="ps-muted">
                      来源需求 {{ row.source_demand_qty }}
                    </div>
                  </td>
                  <td>
                    <StatusTag kind="requestState" :value="row.state" />
                    <div v-if="row.confirmed_at" class="ps-muted">
                      确认 {{ formatDateTime(row.confirmed_at) }}
                    </div>
                    <div v-if="row.cancelled_at" class="ps-muted">
                      取消 {{ formatDateTime(row.cancelled_at) }}
                    </div>
                  </td>
                  <td class="ps-wrap">
                    <template v-if="row.project_id">
                      <RouterLink
                        class="ps-link ps-mono"
                        :to="{ name: 'project-detail', params: { id: row.project_id } }"
                      >
                        {{ row.project_code }}
                      </RouterLink>
                      <div>{{ row.project_name }}</div>
                      <div class="ps-muted">
                        {{ row.bom_code }} {{ row.bom_name }} · 版本 {{ row.bom_version ?? '—' }}
                      </div>
                      <div class="ps-muted">
                        计划 {{ row.planned_quantity ?? '—' }} · 基准
                        {{ row.basis ? shortageBasisLabel(row.basis) : '—' }}
                      </div>
                    </template>
                    <span v-else class="ps-muted">不关联项目</span>
                  </td>
                  <td class="ps-wrap">
                    <div>{{ row.notes || '—' }}</div>
                    <div class="ps-muted">{{ sourceRefSummary(row) }}</div>
                  </td>
                  <td class="ps-nowrap">
                    <div class="ps-actions">
                      <button
                        type="button"
                        class="ps-link"
                        @click="openRequestDetail(row.id)"
                      >
                        查看
                      </button>
                      <button
                        v-if="canWrite && row.state === 'open'"
                        type="button"
                        class="ps-link"
                        @click="openEditRequest(row)"
                      >
                        编辑
                      </button>
                      <button
                        v-if="canWrite && row.state === 'open'"
                        type="button"
                        class="ps-link"
                        @click="confirmRequest(row)"
                      >
                        确认
                      </button>
                      <button
                        v-if="
                          canWrite &&
                          row.state !== 'cancelled' &&
                          !isPositiveDecimal(row.allocated_qty)
                        "
                        type="button"
                        class="ps-link"
                        @click="cancelRequest(row)"
                      >
                        取消
                      </button>
                      <span
                        v-if="
                          canWrite &&
                          row.state !== 'cancelled' &&
                          isPositiveDecimal(row.allocated_qty)
                        "
                        class="ps-muted"
                      >
                        已分配，不可取消
                      </span>
                    </div>
                  </td>
                </tr>
                <tr v-if="!requests.length">
                  <td colspan="8">
                    <div class="ps-empty">
                      {{ requestLoading ? '加载中…' : requestError ? '加载失败，请重试' : '没有符合条件的采购申请' }}
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="ps-pagination">
            <NPagination
              :page="requestPage"
              :page-size="requestPageSize"
              :item-count="requestTotal"
              :page-sizes="[10, 20, 50]"
              show-size-picker
              @update:page="onRequestPageChange"
              @update:page-size="onRequestPageSizeChange"
            />
          </div>
        </NTabPane>

        <NTabPane name="orders" tab="采购订单">
          <div class="ps-filters">
            <div class="ps-field" style="grid-column: span 2">
              <span class="ps-field-label">关键词（订单号 / 供应商 / 备注）</span>
              <NInput
                v-model:value="orderFilters.q"
                placeholder="输入关键词后回车查询"
                clearable
                @keyup.enter="searchOrders"
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">状态</span>
              <NSelect
                v-model:value="orderFilters.state"
                :options="orderStateOptions"
                placeholder="全部状态"
                clearable
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">供应商</span>
              <NSelect
                v-model:value="orderFilters.supplier_id"
                :options="supplierFilterOptions"
                placeholder="全部供应商"
                clearable
                filterable
              />
              <span v-if="referenceErrors.suppliers" class="ps-muted" style="color: var(--ps-warning)">
                供应商选项加载失败
              </span>
            </div>
            <div class="ps-field">
              <span class="ps-field-label">物料</span>
              <PartSelect v-model="orderFilters.part_id" placeholder="全部物料" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">下单时间范围</span>
              <NDatePicker
                v-model:value="orderFilters.orderedRange"
                type="daterange"
                clearable
                style="width: 100%"
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">排序</span>
              <NSelect v-model:value="orderFilters.sort" :options="orderSortOptions" />
            </div>
          </div>
          <div class="ps-actions" style="margin-top: 12px">
            <NButton type="primary" size="small" :loading="orderLoading" @click="searchOrders">
              查询
            </NButton>
            <NButton size="small" @click="resetOrderFilters">重置</NButton>
            <div class="ps-toolbar-spacer" />
            <NButton v-if="canWrite" size="small" type="primary" @click="openOrderCreate">
              新建草稿订单
            </NButton>
            <NButton size="small" tag="a" :href="orderCsvHref" secondary>导出 CSV</NButton>
            <NButton size="small" tag="a" :href="orderXlsxHref" secondary>导出 XLSX</NButton>
          </div>
          <ErrorAlert :error="orderError" title="采购订单加载失败" style="margin-top: 12px" />
          <div class="ps-table-wrap" style="margin-top: 10px">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>订单号</th>
                  <th>供应商</th>
                  <th>状态</th>
                  <th class="ps-num">明细数</th>
                  <th>下单时间</th>
                  <th>创建 / 关闭 / 取消</th>
                  <th>备注</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="order in orders" :key="order.id">
                  <td>
                    <RouterLink
                      class="ps-link ps-mono"
                      :to="{ name: 'purchase-order-detail', params: { id: order.id } }"
                    >
                      {{ order.order_no || order.id.slice(0, 8) }}
                    </RouterLink>
                  </td>
                  <td>{{ order.supplier_name }}</td>
                  <td><StatusTag kind="orderState" :value="order.state" /></td>
                  <td class="ps-num">{{ order.item_count }}</td>
                  <td class="ps-nowrap">{{ formatDateTime(order.ordered_at) }}</td>
                  <td class="ps-nowrap ps-muted">
                    <div>创建 {{ formatDateTime(order.created_at) }}</div>
                    <div v-if="order.closed_at">关闭 {{ formatDateTime(order.closed_at) }}</div>
                    <div v-if="order.cancelled_at">取消 {{ formatDateTime(order.cancelled_at) }}</div>
                  </td>
                  <td class="ps-wrap">{{ order.notes || '—' }}</td>
                  <td class="ps-nowrap">
                    <RouterLink
                      class="ps-link"
                      :to="{ name: 'purchase-order-detail', params: { id: order.id } }"
                    >
                      查看
                    </RouterLink>
                  </td>
                </tr>
                <tr v-if="!orders.length">
                  <td colspan="8">
                    <div class="ps-empty">
                      {{ orderLoading ? '加载中…' : orderError ? '加载失败，请重试' : '没有符合条件的采购订单' }}
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="ps-pagination">
            <NPagination
              :page="orderPage"
              :page-size="orderPageSize"
              :item-count="orderTotal"
              :page-sizes="[10, 20, 50]"
              show-size-picker
              @update:page="onOrderPageChange"
              @update:page-size="onOrderPageSizeChange"
            />
          </div>
        </NTabPane>
      </NTabs>
    </div>

    <NModal
      v-model:show="requestModalOpen"
      preset="card"
      :title="requestEditing ? '编辑采购申请' : '新建手工采购申请'"
      :style="{ width: 'min(560px, calc(100vw - 24px))' }"
      :mask-closable="!requestSubmitting"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="requestFormError" title="保存采购申请失败" />
        <div class="ps-field">
          <label class="ps-field-label">物料（必填）</label>
          <div v-if="requestEditing" class="ps-hint-box">
            {{ requestEditing.part_internal_code }} · {{ requestEditing.part_name }}（
            {{ requestEditing.part_base_unit }}）
          </div>
          <PartSelect v-else v-model="requestForm.part_id" placeholder="搜索物料编号或名称" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">申请数量（必填，十进制字符串）</label>
          <NInput
            v-model:value="requestForm.quantity"
            :placeholder="requestEditing ? requestEditing.requested_qty : '例如 100'"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">备注（可选）</label>
          <NInput
            v-model:value="requestForm.notes"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 5 }"
          />
        </div>
        <div class="ps-hint-box">
          手工申请状态为待处理；只有待处理申请可以编辑数量与备注。确认后才能参与合并下单。
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="requestSubmitting" @click="requestModalOpen = false">取消</NButton>
          <NButton type="primary" :loading="requestSubmitting" @click="saveRequest">
            {{ requestEditing ? '保存' : '创建' }}
          </NButton>
        </div>
      </div>
    </NModal>

    <NModal
      :show="requestDetailOpen"
      preset="card"
      title="采购申请详情"
      :style="{ width: 'min(820px, calc(100vw - 24px))' }"
      :content-style="{ maxHeight: '74vh', overflow: 'auto' }"
      @update:show="(value) => { if (!value) closeRequestDetail() }"
    >
      <div v-if="requestDetailLoading" class="ps-empty">加载中…</div>
      <ErrorAlert v-else-if="requestDetailError" :error="requestDetailError" title="采购申请详情加载失败" />
      <div v-else-if="requestDetail" class="ps-stack" style="gap: 12px">
        <dl class="ps-kv">
          <dt>物料</dt>
          <dd>
            <RouterLink
              class="ps-link ps-mono"
              :to="{ name: 'part-detail', params: { id: requestDetail.part_id } }"
            >
              {{ requestDetail.part_internal_code }}
            </RouterLink>
            · {{ requestDetail.part_name }}（{{ requestDetail.part_base_unit }}）
          </dd>
          <dt>来源 / 状态</dt>
          <dd>
            <StatusTag kind="requestSource" :value="requestDetail.source_type" />
            <StatusTag kind="requestState" :value="requestDetail.state" />
          </dd>
          <dt>申请 / 已分配 / 剩余</dt>
          <dd>
            {{ formatQuantity(requestDetail.requested_qty, requestDetail.part_base_unit) }} /
            {{ formatQuantity(requestDetail.allocated_qty, requestDetail.part_base_unit) }} /
            {{ formatQuantity(requestDetail.remaining_qty, requestDetail.part_base_unit) }}
            <span class="ps-muted">
              · 来源需求 {{ requestDetail.source_demand_qty }}
            </span>
          </dd>
          <dt>项目 / BOM</dt>
          <dd>
            <template v-if="requestDetail.project_id">
              {{ requestDetail.project_code }} {{ requestDetail.project_name }} ·
              {{ requestDetail.bom_code }} {{ requestDetail.bom_name }} · 版本
              {{ requestDetail.bom_version }} · 计划 {{ requestDetail.planned_quantity }} · 基准
              {{ requestDetail.basis ? shortageBasisLabel(requestDetail.basis) : '—' }}
            </template>
            <span v-else class="ps-muted">不关联项目</span>
          </dd>
          <dt>备注</dt>
          <dd style="white-space: pre-wrap">{{ requestDetail.notes || '—' }}</dd>
          <dt>创建 / 更新</dt>
          <dd>
            {{ formatDateTime(requestDetail.created_at) }} /
            {{ formatDateTime(requestDetail.updated_at) }}
          </dd>
          <dt>确认 / 取消</dt>
          <dd>
            {{ formatDateTime(requestDetail.confirmed_at) }} /
            {{ formatDateTime(requestDetail.cancelled_at) }}
          </dd>
          <dt>来源摘要</dt>
          <dd>{{ sourceRefSummary(requestDetail) }}</dd>
        </dl>
        <div>
          <div class="ps-section-title">
            <span>订单分配（{{ requestDetail.allocations.length }}）</span>
          </div>
          <div v-if="requestDetail.allocations.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>采购订单</th>
                  <th>供应商</th>
                  <th>订单状态</th>
                  <th class="ps-num">分配数量</th>
                  <th>分配时间</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="allocation in requestDetail.allocations"
                  :key="allocation.id"
                >
                  <td>
                    <RouterLink
                      class="ps-link ps-mono"
                      :to="{
                        name: 'purchase-order-detail',
                        params: { id: allocation.purchase_order_id },
                      }"
                      @click="requestDetailOpen = false"
                    >
                      {{ allocation.order_no || allocation.purchase_order_id.slice(0, 8) }}
                    </RouterLink>
                  </td>
                  <td>{{ allocation.supplier_name }}</td>
                  <td><StatusTag kind="orderState" :value="allocation.order_state" /></td>
                  <td class="ps-num">
                    {{ formatQuantity(allocation.allocated_qty, requestDetail.part_base_unit) }}
                  </td>
                  <td class="ps-nowrap">{{ formatDateTime(allocation.created_at) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ps-empty">尚未分配到采购订单</div>
        </div>
        <div v-if="requestDetail.source_ref">
          <template v-if="sourceRefRoots(requestDetail.source_ref).length">
            <div class="ps-section-title">
              <span>根计划（{{ sourceRefRoots(requestDetail.source_ref).length }}）</span>
            </div>
            <div class="ps-table-wrap">
              <table class="ps-table">
                <thead>
                  <tr>
                    <th>项目</th>
                    <th>BOM</th>
                    <th>版本</th>
                    <th class="ps-num">计划数量</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(root, index) in sourceRefRoots(requestDetail.source_ref)" :key="index">
                    <td>{{ root.project_code ?? '—' }}</td>
                    <td>{{ root.bom_code ?? '—' }}</td>
                    <td>{{ root.version ?? '—' }}</td>
                    <td class="ps-num">{{ root.planned_quantity ?? '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
          <template v-if="sourceRefLines(requestDetail.source_ref).length">
            <div class="ps-section-title">
              <span>采购来源追溯（{{ sourceRefLines(requestDetail.source_ref).length }} 条）</span>
            </div>
            <div class="ps-table-wrap">
              <table class="ps-table">
                <thead>
                  <tr>
                    <th class="ps-num">层级</th>
                    <th>来源 BOM / 版本</th>
                    <th>位号</th>
                    <th class="ps-num">单台用量</th>
                    <th class="ps-num">根乘数</th>
                    <th>来源路径</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="(line, index) in sourceRefLines(requestDetail.source_ref)"
                    :key="index"
                  >
                    <td class="ps-num">{{ line.level ?? 1 }}</td>
                    <td>{{ line.bom_code ?? '—' }}@{{ line.bom_version ?? '—' }}</td>
                    <td class="ps-wrap">{{ line.designators || '—' }}</td>
                    <td class="ps-num">{{ line.per_unit_quantity ?? '—' }}</td>
                    <td class="ps-num">{{ line.root_multiplier ?? '—' }}</td>
                    <td class="ps-wrap ps-muted">{{ sourceRefPath(line) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
          <div class="ps-section-title"><span>来源原始数据（source_ref）</span></div>
          <pre class="ps-pre">{{ pretty(requestDetail.source_ref) }}</pre>
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton @click="closeRequestDetail">关闭</NButton>
        </div>
      </div>
    </NModal>

    <NModal
      v-model:show="lowStockOpen"
      preset="card"
      title="从低库存生成采购申请"
      :style="{ width: 'min(720px, calc(100vw - 24px))' }"
      :content-style="{ maxHeight: '74vh', overflow: 'auto' }"
      :mask-closable="!lowStockSubmitting"
    >
      <div class="ps-stack" style="gap: 12px">
        <div class="ps-hint-box">
          将为所有“启用、已设置最低库存且可用库存低于最低库存”的物料生成低库存申请（数量 = 最低库存 - 可用库存）。
          已有相同低库存申请的物料会被跳过并列出原因。
        </div>
        <ErrorAlert :error="lowStockError" title="生成低库存申请失败" />
        <div class="ps-field">
          <label class="ps-field-label">备注（可选，写入新生成的申请）</label>
          <NInput v-model:value="lowStockNotes" :disabled="Boolean(lowStockResult)" />
        </div>
        <template v-if="lowStockResult">
          <NAlert type="success" :bordered="false" title="生成结果">
            新建 {{ lowStockResult.created.length }} 条，跳过 {{ lowStockResult.skipped.length }} 条。
          </NAlert>
          <div>
            <div class="ps-section-title"><span>已创建</span></div>
            <div v-if="lowStockResult.created.length" class="ps-table-wrap">
              <table class="ps-table">
                <thead>
                  <tr>
                    <th>物料</th>
                    <th class="ps-num">申请数量</th>
                    <th class="ps-num">来源需求</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in lowStockResult.created" :key="item.id">
                    <td>
                      <span class="ps-mono">{{ item.part_internal_code }}</span> · {{ item.part_name }}
                    </td>
                    <td class="ps-num">
                      {{ formatQuantity(item.requested_qty, item.part_base_unit) }}
                    </td>
                    <td class="ps-num">
                      {{ formatQuantity(item.source_demand_qty, item.part_base_unit) }}
                    </td>
                    <td>
                      <button
                        type="button"
                        class="ps-link"
                        @click="openLowStockRequest(item.id)"
                      >
                        查看
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-else class="ps-empty">没有新建申请</div>
          </div>
          <div>
            <div class="ps-section-title"><span>已跳过</span></div>
            <div v-if="lowStockResult.skipped.length" class="ps-table-wrap">
              <table class="ps-table">
                <thead>
                  <tr>
                    <th>物料</th>
                    <th>原因</th>
                    <th>说明</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in lowStockResult.skipped" :key="`${item.part_id}-${item.reason}`">
                    <td class="ps-mono">{{ item.internal_code ?? item.part_id }}</td>
                    <td>{{ lowStockSkipReasonLabel(item.reason) }}</td>
                    <td class="ps-wrap">{{ item.message }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-else class="ps-empty">没有跳过项</div>
          </div>
        </template>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="lowStockSubmitting" @click="lowStockOpen = false">
            {{ lowStockResult ? '关闭' : '取消' }}
          </NButton>
          <NButton
            v-if="!lowStockResult"
            type="primary"
            :loading="lowStockSubmitting"
            @click="submitLowStock"
          >
            生成申请
          </NButton>
        </div>
      </div>
    </NModal>

    <MergePreviewModal
      v-model:show="mergeOpen"
      :request-ids="mergeRequestIds"
      @created="(order) => onOrderCreated(order.id)"
    />

    <PurchaseOrderFormModal
      v-model:show="orderFormOpen"
      :order="null"
      @saved="onOrderFormSaved"
    />
  </div>
</template>
