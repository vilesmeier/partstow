<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NButton,
  NCheckbox,
  NDatePicker,
  NInput,
  NPagination,
  NSelect,
  NTabs,
  NTabPane,
  useDialog,
  useMessage,
} from 'naive-ui'
import { RouterLink, useRoute } from 'vue-router'

import { inventoryApi, locationsApi, projectsApi } from '@/api/endpoints'
import type {
  LocationView,
  LotView,
  MovementView,
  ProjectView,
  StockItemView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import PartSelect from '@/components/PartSelect.vue'
import StatusTag from '@/components/StatusTag.vue'
import AdjustModal from '@/components/inventory/AdjustModal.vue'
import IssueModal from '@/components/inventory/IssueModal.vue'
import ReceiveModal from '@/components/inventory/ReceiveModal.vue'
import ReverseModal from '@/components/inventory/ReverseModal.vue'
import TransferModal from '@/components/inventory/TransferModal.vue'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime, formatQuantity } from '@/utils/format'

type TabKey = 'stock' | 'lots' | 'movements'

const route = useRoute()
const dialog = useDialog()
const message = useMessage()
const auth = useAuthStore()

const canWriteInventory = computed(() => auth.hasPermission('inventory.write'))
const canEditMaterial = computed(() => auth.hasPermission('material.edit'))

const initialTab = ((): TabKey => {
  const tab = route.query.tab
  return tab === 'lots' || tab === 'movements' ? tab : 'stock'
})()
const activeTab = ref<TabKey>(initialTab)

const locations = ref<LocationView[]>([])

// ------------------------------------------------------------------ stock
const stockFilters = reactive({
  q: typeof route.query.q === 'string' ? route.query.q : '',
  part_id: typeof route.query.part_id === 'string' ? route.query.part_id : (null as string | null),
  location_id:
    typeof route.query.location_id === 'string' ? route.query.location_id : (null as string | null),
  availability:
    typeof route.query.availability === 'string' ? route.query.availability : (null as string | null),
  include_zero: true,
  sort: 'part_code',
})
const stockItems = ref<StockItemView[]>([])
const stockTotal = ref(0)
const stockPage = ref(1)
const stockPageSize = ref(20)
const stockLoading = ref(false)
const stockError = ref<unknown>(null)

// ------------------------------------------------------------------ lots
const lotFilters = reactive({
  q: '',
  part_id: null as string | null,
  status: null as string | null,
  sort: '-received_at',
})
const lots = ref<LotView[]>([])
const lotsTotal = ref(0)
const lotsPage = ref(1)
const lotsPageSize = ref(20)
const lotsLoading = ref(false)
const lotsError = ref<unknown>(null)

// ------------------------------------------------------------------ movements
const movementFilters = reactive({
  part_id:
    typeof route.query.part_id === 'string' ? route.query.part_id : (null as string | null),
  project_id:
    typeof route.query.project_id === 'string' ? route.query.project_id : (null as string | null),
  location_id: null as string | null,
  type: null as string | null,
  dateRange: null as [number, number] | null,
  sort: '-occurred_at',
})
const movements = ref<MovementView[]>([])
const movementsTotal = ref(0)
const movementsPage = ref(1)
const movementsPageSize = ref(20)
const movementsLoading = ref(false)
const movementsError = ref<unknown>(null)

// ------------------------------------------------------------------ modals
const receiveShow = ref(false)
const issueShow = ref(false)
const transferShow = ref(false)
const adjustShow = ref(false)
const reverseShow = ref(false)
const activeStockItem = ref<StockItemView | null>(null)
const reverseMovement = ref<MovementView | null>(null)

const projects = ref<ProjectView[]>([])

const projectFilterOptions = computed(() =>
  projects.value.map((project) => ({
    label: `${project.code} · ${project.name}${project.status === 'archived' ? '（已归档）' : ''}`,
    value: project.id,
  })),
)

const locationFilterOptions = computed(() =>
  [...locations.value]
    .sort((a, b) => a.path.join('/').localeCompare(b.path.join('/'), 'zh-CN'))
    .map((location) => ({
      label:
        `${location.path.join(' / ')}（${location.code}）` +
        (location.availability === 'quarantine' ? ' · 隔离' : '') +
        (location.status !== 'active' ? ' · 已停用' : ''),
      value: location.id,
    })),
)

const availabilityOptions = [
  { label: '正常可用', value: 'normal' },
  { label: '隔离（不计可用量）', value: 'quarantine' },
]

const lotStatusOptions = [
  { label: '正常', value: 'active' },
  { label: '已归档', value: 'archived' },
]

const movementTypeOptions = [
  { label: '入库', value: 'receive' },
  { label: '出库', value: 'issue' },
  { label: '移库转出', value: 'transfer_out' },
  { label: '移库转入', value: 'transfer_in' },
  { label: '盘点调整', value: 'adjustment' },
  { label: '冲销', value: 'reversal' },
]

const stockSortOptions = [
  { label: '物料编号 A→Z', value: 'part_code' },
  { label: '物料编号 Z→A', value: '-part_code' },
  { label: '库位编码 A→Z', value: 'location_code' },
  { label: '批次号 A→Z', value: 'lot_code' },
  { label: '最近更新优先', value: '-updated_at' },
  { label: '数量从大到小', value: '-quantity' },
  { label: '数量从小到大', value: 'quantity' },
]

const lotSortOptions = [
  { label: '物料编号 A→Z', value: 'part_code' },
  { label: '最近入库优先', value: '-received_at' },
  { label: '最早入库优先', value: 'received_at' },
  { label: '批次号 A→Z', value: 'lot_code' },
  { label: '最近更新优先', value: '-updated_at' },
]

const movementSortOptions = [
  { label: '时间从新到旧', value: '-occurred_at' },
  { label: '时间从旧到新', value: 'occurred_at' },
  { label: '类型 A→Z', value: 'type' },
  { label: '类型 Z→A', value: '-type' },
]

async function loadLocations(): Promise<void> {
  try {
    locations.value = await locationsApi.list()
  } catch {
    locations.value = []
  }
}

async function loadProjects(): Promise<void> {
  try {
    const page = await projectsApi.list({ page: 1, page_size: 100, sort: 'code' })
    projects.value = page.items
  } catch {
    projects.value = []
  }
}

async function loadStock(nextPage = stockPage.value): Promise<void> {
  stockLoading.value = true
  stockError.value = null
  try {
    const result = await inventoryApi.listStock({
      page: nextPage,
      page_size: stockPageSize.value,
      q: stockFilters.q.trim() || undefined,
      part_id: stockFilters.part_id ?? undefined,
      location_id: stockFilters.location_id ?? undefined,
      availability: stockFilters.availability ?? undefined,
      include_zero: stockFilters.include_zero,
      sort: stockFilters.sort,
    })
    stockItems.value = result.items
    stockTotal.value = result.total
    stockPage.value = result.page
    if (result.items.length === 0 && result.page > 1 && result.total > 0) {
      await loadStock(result.pages)
    }
  } catch (err) {
    stockError.value = err
    stockItems.value = []
    stockTotal.value = 0
  } finally {
    stockLoading.value = false
  }
}

async function loadLots(nextPage = lotsPage.value): Promise<void> {
  lotsLoading.value = true
  lotsError.value = null
  try {
    const result = await inventoryApi.listLots({
      page: nextPage,
      page_size: lotsPageSize.value,
      q: lotFilters.q.trim() || undefined,
      part_id: lotFilters.part_id ?? undefined,
      status: lotFilters.status ?? undefined,
      sort: lotFilters.sort,
    })
    lots.value = result.items
    lotsTotal.value = result.total
    lotsPage.value = result.page
    if (result.items.length === 0 && result.page > 1 && result.total > 0) {
      await loadLots(result.pages)
    }
  } catch (err) {
    lotsError.value = err
    lots.value = []
    lotsTotal.value = 0
  } finally {
    lotsLoading.value = false
  }
}

async function loadMovements(nextPage = movementsPage.value): Promise<void> {
  movementsLoading.value = true
  movementsError.value = null
  try {
    const range = movementFilters.dateRange
    const result = await inventoryApi.listMovements({
      page: nextPage,
      page_size: movementsPageSize.value,
      part_id: movementFilters.part_id ?? undefined,
      project_id: movementFilters.project_id ?? undefined,
      location_id: movementFilters.location_id ?? undefined,
      type: movementFilters.type ?? undefined,
      date_from: range ? new Date(range[0]).toISOString() : undefined,
      date_to: range ? new Date(range[1]).toISOString() : undefined,
      sort: movementFilters.sort,
    })
    movements.value = result.items
    movementsTotal.value = result.total
    movementsPage.value = result.page
    if (result.items.length === 0 && result.page > 1 && result.total > 0) {
      await loadMovements(result.pages)
    }
  } catch (err) {
    movementsError.value = err
    movements.value = []
    movementsTotal.value = 0
  } finally {
    movementsLoading.value = false
  }
}

function reloadActive(): void {
  if (activeTab.value === 'stock') void loadStock(stockPage.value)
  else if (activeTab.value === 'lots') void loadLots(lotsPage.value)
  else void loadMovements(movementsPage.value)
}

function searchStock(): void {
  void loadStock(1)
}
function resetStock(): void {
  stockFilters.q = ''
  stockFilters.part_id = null
  stockFilters.location_id = null
  stockFilters.availability = null
  stockFilters.include_zero = true
  stockFilters.sort = 'part_code'
  void loadStock(1)
}
function searchLots(): void {
  void loadLots(1)
}
function resetLots(): void {
  lotFilters.q = ''
  lotFilters.part_id = null
  lotFilters.status = null
  lotFilters.sort = '-received_at'
  void loadLots(1)
}
function searchMovements(): void {
  void loadMovements(1)
}
function resetMovements(): void {
  movementFilters.part_id = null
  movementFilters.project_id = null
  movementFilters.location_id = null
  movementFilters.type = null
  movementFilters.dateRange = null
  movementFilters.sort = '-occurred_at'
  void loadMovements(1)
}

function onStockPageChange(next: number): void {
  void loadStock(next)
}
function onStockPageSizeChange(size: number): void {
  stockPageSize.value = size
  void loadStock(1)
}
function onLotsPageChange(next: number): void {
  void loadLots(next)
}
function onLotsPageSizeChange(size: number): void {
  lotsPageSize.value = size
  void loadLots(1)
}
function onMovementsPageChange(next: number): void {
  void loadMovements(next)
}
function onMovementsPageSizeChange(size: number): void {
  movementsPageSize.value = size
  void loadMovements(1)
}

function openIssue(item: StockItemView): void {
  activeStockItem.value = item
  issueShow.value = true
}
function openTransfer(item: StockItemView): void {
  activeStockItem.value = item
  transferShow.value = true
}
function openAdjust(item: StockItemView): void {
  activeStockItem.value = item
  adjustShow.value = true
}
function openReverse(movement: MovementView): void {
  reverseMovement.value = movement
  reverseShow.value = true
}

function archiveLot(lot: LotView): void {
  dialog.warning({
    title: '归档批次',
    content: `确定归档批次“${lot.lot_code}”（${lot.part_internal_code}）吗？仍有库存的批次不能归档。`,
    positiveText: '归档',
    negativeText: '取消',
    onPositiveClick: async () => {
      lotsError.value = null
      try {
        await inventoryApi.archiveLot(lot.id)
        message.success('批次已归档')
        await loadLots(lotsPage.value)
      } catch (err) {
        lotsError.value = err
      }
    },
  })
}

watch(activeTab, (tab) => {
  if (tab === 'stock') void loadStock(stockPage.value)
  else if (tab === 'lots') void loadLots(lotsPage.value)
  else void loadMovements(movementsPage.value)
})

onMounted(async () => {
  void loadLocations()
  void loadProjects()
  if (activeTab.value === 'stock') await loadStock(1)
  else if (activeTab.value === 'lots') await loadLots(1)
  else await loadMovements(1)
})
</script>

<template>
  <div>
    <PageHeader
      title="库存"
      subtitle="管理批次、库位结存与库存流水。可用量仅统计正常库位；隔离库位库存计入实物总量。"
    />

    <div class="ps-card">
      <NTabs v-model:value="activeTab" type="line">
        <NTabPane name="stock" tab="结存">
          <div class="ps-row" style="margin-bottom: 10px">
            <span class="ps-hint-box">
              可用量 = 正常库位的结存之和；隔离库位不计入可用量。每笔写操作都以十进制字符串提交数量并携带幂等键。
            </span>
          </div>
          <div class="ps-filters">
            <div class="ps-field">
              <span class="ps-field-label">关键词（物料编号 / 名称）</span>
              <NInput
                v-model:value="stockFilters.q"
                placeholder="输入后回车查询"
                clearable
                @keyup.enter="searchStock"
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">物料</span>
              <PartSelect v-model="stockFilters.part_id" placeholder="全部物料" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">库位（含子库位）</span>
              <NSelect
                v-model:value="stockFilters.location_id"
                :options="locationFilterOptions"
                placeholder="全部库位"
                clearable
                filterable
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">可用性</span>
              <NSelect
                v-model:value="stockFilters.availability"
                :options="availabilityOptions"
                placeholder="全部"
                clearable
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">排序</span>
              <NSelect v-model:value="stockFilters.sort" :options="stockSortOptions" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">显示选项</span>
              <div class="ps-row" style="min-height: 34px">
                <NCheckbox v-model:checked="stockFilters.include_zero">包含零库存</NCheckbox>
              </div>
            </div>
          </div>
          <div class="ps-row" style="margin-top: 12px">
            <NButton type="primary" :loading="stockLoading" @click="searchStock">查询</NButton>
            <NButton @click="resetStock">重置</NButton>
            <div class="ps-toolbar-spacer" />
            <NButton v-if="canWriteInventory" type="primary" @click="receiveShow = true">
              手工入库
            </NButton>
          </div>

          <div style="margin-top: 10px">
            <ErrorAlert :error="stockError" title="结存加载失败" />
          </div>

          <div class="ps-table-wrap" style="margin-top: 10px">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>物料</th>
                  <th>批次</th>
                  <th>库位</th>
                  <th class="ps-num">数量</th>
                  <th>revision</th>
                  <th>更新时间</th>
                  <th v-if="canWriteInventory">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in stockItems" :key="item.id">
                  <td>
                    <RouterLink class="ps-link ps-mono" :to="{ name: 'part-detail', params: { id: item.part_id } }">
                      {{ item.part_internal_code }}
                    </RouterLink>
                    <div class="ps-muted">{{ item.part_name }}</div>
                  </td>
                  <td>
                    <div class="ps-mono">{{ item.lot_code }}</div>
                    <div v-if="item.external_lot" class="ps-muted">外部批号：{{ item.external_lot }}</div>
                  </td>
                  <td>
                    <div>{{ item.location_code }} · {{ item.location_name }}</div>
                    <StatusTag kind="availability" :value="item.location_availability" />
                  </td>
                  <td class="ps-num ps-strong">{{ formatQuantity(item.quantity, item.base_unit) }}</td>
                  <td class="ps-mono">{{ item.revision }}</td>
                  <td class="ps-nowrap ps-muted">{{ formatDateTime(item.updated_at) }}</td>
                  <td v-if="canWriteInventory" class="ps-nowrap">
                    <div class="ps-actions">
                      <button type="button" class="ps-link" @click="openIssue(item)">出库</button>
                      <button type="button" class="ps-link" @click="openTransfer(item)">移库</button>
                      <button type="button" class="ps-link" @click="openAdjust(item)">盘点</button>
                    </div>
                  </td>
                </tr>
                <tr v-if="!stockItems.length">
                  <td :colspan="canWriteInventory ? 7 : 6">
                    <div class="ps-empty">
                      {{ stockLoading ? '加载中…' : stockError ? '加载失败，请重试' : '没有符合条件的库存结存' }}
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="ps-pagination">
            <NPagination
              :page="stockPage"
              :page-size="stockPageSize"
              :item-count="stockTotal"
              :page-sizes="[10, 20, 50, 100]"
              show-size-picker
              @update:page="onStockPageChange"
              @update:page-size="onStockPageSizeChange"
            />
          </div>
        </NTabPane>

        <NTabPane name="lots" tab="批次">
          <div class="ps-filters">
            <div class="ps-field">
              <span class="ps-field-label">关键词（批号 / 外部批号 / 物料）</span>
              <NInput
                v-model:value="lotFilters.q"
                placeholder="输入后回车查询"
                clearable
                @keyup.enter="searchLots"
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">物料</span>
              <PartSelect v-model="lotFilters.part_id" placeholder="全部物料" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">批次状态</span>
              <NSelect
                v-model:value="lotFilters.status"
                :options="lotStatusOptions"
                placeholder="全部"
                clearable
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">排序</span>
              <NSelect v-model:value="lotFilters.sort" :options="lotSortOptions" />
            </div>
          </div>
          <div class="ps-row" style="margin-top: 12px">
            <NButton type="primary" :loading="lotsLoading" @click="searchLots">查询</NButton>
            <NButton @click="resetLots">重置</NButton>
          </div>

          <div style="margin-top: 10px">
            <ErrorAlert :error="lotsError" title="批次操作失败" />
          </div>

          <div class="ps-table-wrap" style="margin-top: 10px">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>物料</th>
                  <th>内部批号</th>
                  <th>外部批号</th>
                  <th>来源</th>
                  <th>入库时间</th>
                  <th>生产日期 / 有效期</th>
                  <th class="ps-num">批次总量</th>
                  <th>状态</th>
                  <th v-if="canEditMaterial">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="lot in lots" :key="lot.id">
                  <td>
                    <RouterLink class="ps-link ps-mono" :to="{ name: 'part-detail', params: { id: lot.part_id } }">
                      {{ lot.part_internal_code }}
                    </RouterLink>
                    <div class="ps-muted">{{ lot.part_name }}</div>
                  </td>
                  <td class="ps-mono">{{ lot.lot_code }}</td>
                  <td>{{ lot.external_lot ?? '—' }}</td>
                  <td>{{ lot.source ?? '—' }}</td>
                  <td class="ps-nowrap">{{ formatDateTime(lot.received_at) }}</td>
                  <td class="ps-nowrap">
                    {{ lot.mfg_date ?? '—' }} / {{ lot.expiry_date ?? '—' }}
                  </td>
                  <td class="ps-num ps-strong">
                    {{ formatQuantity(lot.total_quantity, lot.base_unit) }}
                  </td>
                  <td><StatusTag kind="lot" :value="lot.status" /></td>
                  <td v-if="canEditMaterial" class="ps-nowrap">
                    <button
                      v-if="lot.status !== 'archived'"
                      type="button"
                      class="ps-link"
                      @click="archiveLot(lot)"
                    >
                      归档
                    </button>
                    <span v-else class="ps-muted">—</span>
                  </td>
                </tr>
                <tr v-if="!lots.length">
                  <td :colspan="canEditMaterial ? 9 : 8">
                    <div class="ps-empty">
                      {{ lotsLoading ? '加载中…' : lotsError ? '加载失败，请重试' : '没有符合条件的批次' }}
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="ps-pagination">
            <NPagination
              :page="lotsPage"
              :page-size="lotsPageSize"
              :item-count="lotsTotal"
              :page-sizes="[10, 20, 50, 100]"
              show-size-picker
              @update:page="onLotsPageChange"
              @update:page-size="onLotsPageSizeChange"
            />
          </div>
        </NTabPane>

        <NTabPane name="movements" tab="流水">
          <div class="ps-filters">
            <div class="ps-field">
              <span class="ps-field-label">物料</span>
              <PartSelect v-model="movementFilters.part_id" placeholder="全部物料" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">项目（出库关联）</span>
              <NSelect
                v-model:value="movementFilters.project_id"
                :options="projectFilterOptions"
                placeholder="全部项目"
                clearable
                filterable
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">库位（含子库位）</span>
              <NSelect
                v-model:value="movementFilters.location_id"
                :options="locationFilterOptions"
                placeholder="全部库位"
                clearable
                filterable
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">流水类型</span>
              <NSelect
                v-model:value="movementFilters.type"
                :options="movementTypeOptions"
                placeholder="全部类型"
                clearable
              />
            </div>
            <div class="ps-field" style="grid-column: span 2">
              <span class="ps-field-label">发生时间范围</span>
              <NDatePicker
                v-model:value="movementFilters.dateRange"
                type="datetimerange"
                clearable
                style="width: 100%"
              />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">排序</span>
              <NSelect v-model:value="movementFilters.sort" :options="movementSortOptions" />
            </div>
          </div>
          <div class="ps-row" style="margin-top: 12px">
            <NButton type="primary" :loading="movementsLoading" @click="searchMovements">查询</NButton>
            <NButton @click="resetMovements">重置</NButton>
          </div>

          <div style="margin-top: 10px">
            <ErrorAlert :error="movementsError" title="流水操作失败" />
          </div>

          <div class="ps-table-wrap" style="margin-top: 10px">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>发生时间</th>
                  <th>类型</th>
                  <th>物料</th>
                  <th>批次</th>
                  <th>库位</th>
                  <th class="ps-num">变动</th>
                  <th class="ps-num">变更前 → 变更后</th>
                  <th>操作者</th>
                  <th>原因 / 关联</th>
                  <th v-if="canWriteInventory">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="movement in movements" :key="movement.id">
                  <td class="ps-nowrap">{{ formatDateTime(movement.occurred_at) }}</td>
                  <td><StatusTag kind="movement" :value="movement.type" /></td>
                  <td>
                    <RouterLink class="ps-link ps-mono" :to="{ name: 'part-detail', params: { id: movement.part_id } }">
                      {{ movement.part_internal_code }}
                    </RouterLink>
                    <div class="ps-muted">{{ movement.part_name }}</div>
                  </td>
                  <td class="ps-mono">{{ movement.lot_code }}</td>
                  <td>
                    <div>{{ movement.location_code }} {{ movement.location_name }}</div>
                    <StatusTag
                      v-if="movement.location_availability === 'quarantine'"
                      kind="availability"
                      value="quarantine"
                    />
                  </td>
                  <td class="ps-num">{{ formatQuantity(movement.delta_qty, movement.base_unit) }}</td>
                  <td class="ps-num">
                    {{ formatQuantity(movement.before_qty, movement.base_unit) }} →
                    {{ formatQuantity(movement.after_qty, movement.base_unit) }}
                  </td>
                  <td>{{ movement.actor_username ?? '系统' }}</td>
                  <td class="ps-wrap">
                    <div>{{ movement.reason || '—' }}</div>
                    <div v-if="movement.reversal_of_id" class="ps-muted ps-mono">
                      冲销自 {{ movement.reversal_of_id.slice(0, 8) }}…
                    </div>
                    <div v-if="movement.import_job_id" class="ps-muted">
                      来自导入（第 {{ movement.import_row_number }} 行）
                    </div>
                    <div v-if="movement.project_id" class="ps-muted">
                      项目 {{ movement.project_code }} {{ movement.project_name }}
                      <template v-if="movement.bom_code">
                        · {{ movement.bom_code }} {{ movement.bom_name }} /
                        {{ movement.bom_version }}
                      </template>
                    </div>
                    <div class="ps-muted ps-mono">分组 {{ movement.group_id.slice(0, 8) }}…</div>
                  </td>
                  <td v-if="canWriteInventory" class="ps-nowrap">
                    <button
                      v-if="movement.type !== 'reversal'"
                      type="button"
                      class="ps-link"
                      @click="openReverse(movement)"
                    >
                      冲销
                    </button>
                    <span v-else class="ps-muted">不可再冲销</span>
                  </td>
                </tr>
                <tr v-if="!movements.length">
                  <td :colspan="canWriteInventory ? 10 : 9">
                    <div class="ps-empty">
                      {{ movementsLoading ? '加载中…' : movementsError ? '加载失败，请重试' : '没有符合条件的库存流水' }}
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="ps-pagination">
            <NPagination
              :page="movementsPage"
              :page-size="movementsPageSize"
              :item-count="movementsTotal"
              :page-sizes="[10, 20, 50, 100]"
              show-size-picker
              @update:page="onMovementsPageChange"
              @update:page-size="onMovementsPageSizeChange"
            />
          </div>
        </NTabPane>
      </NTabs>
    </div>

    <ReceiveModal v-model:show="receiveShow" @done="reloadActive" />
    <IssueModal v-model:show="issueShow" :stock-item="activeStockItem" @done="reloadActive" />
    <TransferModal v-model:show="transferShow" :stock-item="activeStockItem" @done="reloadActive" />
    <AdjustModal v-model:show="adjustShow" :stock-item="activeStockItem" @done="reloadActive" />
    <ReverseModal v-model:show="reverseShow" :movement="reverseMovement" @done="reloadActive" />
  </div>
</template>
