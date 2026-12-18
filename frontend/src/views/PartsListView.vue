<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { NButton, NCheckbox, NInput, NPagination, NSelect, useMessage } from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import {
  categoriesApi,
  directoryApi,
  exportUrl,
  locationsApi,
  partsApi,
} from '@/api/endpoints'
import type {
  CategoryView,
  LocationView,
  ManufacturerView,
  ParameterDefinitionView,
  PartRead,
  TagView,
} from '@/api/types'
import CategoryTreeSelect from '@/components/CategoryTreeSelect.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import { useAuthStore } from '@/stores/auth'
import { useBulkSelectionStore } from '@/stores/bulkSelection'
import { useMetaStore } from '@/stores/meta'
import { formatDateTime, formatQuantity } from '@/utils/format'

interface ParameterFilterRow {
  key: string | null
  min: string
  max: string
  unit: string | null
}

const auth = useAuthStore()
const meta = useMetaStore()
const bulk = useBulkSelectionStore()
const route = useRoute()
const router = useRouter()
const message = useMessage()

const canEdit = computed(() => auth.hasPermission('material.edit'))
const filters = reactive({
  q: '',
  category_id: null as string | null,
  manufacturer_id: null as string | null,
  stock_status: null as string | null,
  tag: null as string | null,
  package: '',
  status: null as string | null,
  location_id: null as string | null,
  sort: 'internal_code',
})

const parameterDefs = ref<ParameterDefinitionView[]>([])
const parameterFilters = ref<ParameterFilterRow[]>([])

const manufacturers = ref<ManufacturerView[]>([])
const tags = ref<TagView[]>([])
const locations = ref<LocationView[]>([])
const categories = ref<CategoryView[]>([])

const items = ref<PartRead[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const error = ref<unknown>(null)
const selectedIds = ref<string[]>([])

const stockStatusOptions = [
  { label: '有库存', value: 'in_stock' },
  { label: '低库存', value: 'low_stock' },
  { label: '缺货', value: 'out_of_stock' },
]

const statusOptions = [
  { label: '启用', value: 'active' },
  { label: '停用', value: 'inactive' },
  { label: '已归档', value: 'archived' },
]

const sortOptions = [
  { label: '编号 A→Z', value: 'internal_code' },
  { label: '编号 Z→A', value: '-internal_code' },
  { label: '名称 A→Z', value: 'name' },
  { label: '名称 Z→A', value: '-name' },
  { label: '型号 A→Z', value: 'mpn' },
  { label: '最近更新优先', value: '-updated_at' },
  { label: '最早更新优先', value: 'updated_at' },
]

const manufacturerOptions = computed(() =>
  manufacturers.value.map((item) => ({
    label: item.status === 'active' ? item.name : `${item.name}（已停用）`,
    value: item.id,
  })),
)

const tagOptions = computed(() => tags.value.map((tag) => ({ label: tag.name, value: tag.name })))

const locationOptions = computed(() =>
  [...locations.value]
    .sort((a, b) => a.path.join('/').localeCompare(b.path.join('/'), 'zh-CN'))
    .map((location) => ({
      label: `${location.path.join(' / ')}（${location.code}）${
        location.availability === 'quarantine' ? ' · 隔离' : ''
      }${location.status !== 'active' ? ' · 已停用' : ''}`,
      value: location.id,
    })),
)

const categoryOptions = computed(() =>
  categories.value.map((category) => ({
    label: `${category.path.join(' / ')}（${category.code}）`,
    value: category.id,
  })),
)

const parameterOptions = computed(() =>
  parameterDefs.value.map((def) => ({
    label: def.unit_family ? `${def.label}（${def.unit_family}）` : def.label,
    value: def.key,
  })),
)

const allChecked = computed(
  () => items.value.length > 0 && items.value.every((part) => selectedIds.value.includes(part.id)),
)

const exportHref = computed(() =>
  exportUrl('parts', {
    format: 'csv',
    q: filters.q.trim() || undefined,
    category_id: filters.category_id ?? undefined,
    manufacturer_id: filters.manufacturer_id ?? undefined,
    tag: filters.tag ?? undefined,
    package: filters.package.trim() || undefined,
    status: filters.status ?? undefined,
    location_id: filters.location_id ?? undefined,
    stock_status: filters.stock_status ?? undefined,
    parameter_filters: buildParameterFiltersJson(),
  }),
)

const selectedCount = computed(() => selectedIds.value.length)

function buildParameterFiltersJson(): string | undefined {
  const rows = parameterFilters.value
    .filter((row) => row.key && (row.min.trim() !== '' || row.max.trim() !== ''))
    .map((row) => ({
      key: row.key as string,
      min: row.min.trim() === '' ? null : row.min.trim(),
      max: row.max.trim() === '' ? null : row.max.trim(),
      unit: row.unit || null,
    }))
  return rows.length ? JSON.stringify(rows) : undefined
}

function unitOptionsFor(key: string | null): string[] {
  if (!key) return []
  const def = parameterDefs.value.find((item) => item.key === key)
  if (!def || !def.unit_family) return []
  return meta.unitFamilies.find((family) => family.name === def.unit_family)?.units ?? []
}

function onParameterKeyChange(row: ParameterFilterRow): void {
  row.unit = null
}

function addParameterFilter(): void {
  parameterFilters.value.push({ key: null, min: '', max: '', unit: null })
}

function removeParameterFilter(index: number): void {
  parameterFilters.value.splice(index, 1)
}

async function loadParameterDefs(categoryId: string | null): Promise<void> {
  if (!categoryId) {
    parameterDefs.value = []
    parameterFilters.value = []
    return
  }
  try {
    parameterDefs.value = await categoriesApi.parameters(categoryId)
  } catch (err) {
    parameterDefs.value = []
    message.warning('加载分类参数失败，暂时无法按参数筛选')
  }
  parameterFilters.value = parameterFilters.value.filter(
    (row) => row.key && parameterDefs.value.some((def) => def.key === row.key),
  )
}

async function loadReference(): Promise<void> {
  const [categoryResult, manufacturerResult, tagResult, locationResult] = await Promise.allSettled([
    categoriesApi.list(),
    directoryApi.listManufacturers({ page: 1, page_size: 100, sort: 'name' }),
    partsApi.tags(),
    locationsApi.list(),
  ])
  if (categoryResult.status === 'fulfilled') categories.value = categoryResult.value
  if (manufacturerResult.status === 'fulfilled') manufacturers.value = manufacturerResult.value.items
  if (tagResult.status === 'fulfilled') tags.value = tagResult.value
  if (locationResult.status === 'fulfilled') locations.value = locationResult.value
}

async function load(nextPage = page.value): Promise<void> {
  loading.value = true
  error.value = null
  selectedIds.value = []
  try {
    const result = await partsApi.list({
      q: filters.q.trim() || undefined,
      category_id: filters.category_id ?? undefined,
      manufacturer_id: filters.manufacturer_id ?? undefined,
      stock_status: filters.stock_status ?? undefined,
      tag: filters.tag ?? undefined,
      package: filters.package.trim() || undefined,
      status: filters.status ?? undefined,
      location_id: filters.location_id ?? undefined,
      parameter_filters: filters.category_id ? buildParameterFiltersJson() : undefined,
      sort: filters.sort,
      page: nextPage,
      page_size: pageSize.value,
    })
    items.value = result.items
    total.value = result.total
    page.value = result.page
    if (result.items.length === 0 && result.page > 1 && result.total > 0) {
      // The current page no longer exists (e.g. data shrank); go to the last page.
      await load(result.pages)
    }
  } catch (err) {
    error.value = err
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function search(): void {
  void load(1)
}

function reset(): void {
  filters.q = ''
  filters.category_id = null
  filters.manufacturer_id = null
  filters.stock_status = null
  filters.tag = null
  filters.package = ''
  filters.status = null
  filters.location_id = null
  filters.sort = 'internal_code'
  parameterDefs.value = []
  parameterFilters.value = []
  void load(1)
}

function onPageChange(next: number): void {
  void load(next)
}

function onPageSizeChange(size: number): void {
  pageSize.value = size
  void load(1)
}

function toggleAll(checked: boolean): void {
  if (checked) {
    const ids = new Set(selectedIds.value)
    for (const part of items.value) ids.add(part.id)
    selectedIds.value = [...ids]
  } else {
    const pageIds = new Set(items.value.map((part) => part.id))
    selectedIds.value = selectedIds.value.filter((id) => !pageIds.has(id))
  }
}

function toggleRow(partId: string, checked: boolean): void {
  if (checked) {
    if (!selectedIds.value.includes(partId)) selectedIds.value = [...selectedIds.value, partId]
  } else {
    selectedIds.value = selectedIds.value.filter((id) => id !== partId)
  }
}

function goBulkEdit(): void {
  const targets = items.value
    .filter((part) => selectedIds.value.includes(part.id))
    .map((part) => ({
      part_id: part.id,
      revision: part.revision,
      internal_code: part.internal_code,
      name: part.name,
    }))
  if (!targets.length) {
    message.warning('请先在当前页勾选要批量编辑的物料')
    return
  }
  bulk.setTargets(targets)
  void router.push({ name: 'parts-bulk-edit' })
}

function goCompareSelected(): void {
  if (selectedCount.value < 2) {
    message.warning('请先勾选至少 2 个物料进行比较')
    return
  }
  void router.push({
    name: 'compare',
    query: { parts: selectedIds.value.join(',') },
  })
}

function readQuery(): void {
  const query = route.query
  const asString = (value: unknown): string | null =>
    typeof value === 'string' && value.trim() !== '' ? value : null
  filters.q = asString(query.q) ?? ''
  filters.category_id = asString(query.category_id)
  filters.manufacturer_id = asString(query.manufacturer_id)
  filters.stock_status = asString(query.stock_status)
  filters.tag = asString(query.tag)
  filters.package = asString(query.package) ?? ''
  filters.status = asString(query.status)
  filters.location_id = asString(query.location_id)
  filters.sort = asString(query.sort) ?? 'internal_code'
}

watch(
  () => filters.category_id,
  (categoryId) => {
    void loadParameterDefs(categoryId)
  },
)

watch(
  () => route.query,
  () => {
    if (route.name !== 'parts') return
    readQuery()
    if (filters.category_id) void loadParameterDefs(filters.category_id)
    void load(1)
  },
)

onMounted(async () => {
  readQuery()
  await Promise.all([loadReference(), meta.ensureLoaded()])
  if (filters.category_id) await loadParameterDefs(filters.category_id)
  await load(1)
})
</script>

<template>
  <div>
    <PageHeader title="物料" subtitle="按分类、制造商、标签、封装、库位和库存状态检索物料档案。">
      <template #extra>
        <NButton
          v-if="canEdit"
          type="primary"
          @click="router.push({ name: 'part-new' })"
        >
          新建物料
        </NButton>
        <NButton @click="router.push({ name: 'ai-search' })">AI 搜索</NButton>
        <NButton :disabled="selectedCount < 2" @click="goCompareSelected">
          比较所选（{{ selectedCount }}）
        </NButton>
        <NButton tag="a" :href="exportHref" secondary>导出当前筛选 CSV</NButton>
      </template>
    </PageHeader>

    <div class="ps-card">
      <div class="ps-filters">
        <div class="ps-field" style="grid-column: span 2">
          <span class="ps-field-label">关键词（编号 / 名称 / 型号 / 标签）</span>
          <NInput
            v-model:value="filters.q"
            placeholder="输入关键词后回车或点击查询"
            clearable
            @keyup.enter="search"
          />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">分类（含子分类）</span>
          <CategoryTreeSelect v-model="filters.category_id" placeholder="全部分类" />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">制造商</span>
          <NSelect
            v-model:value="filters.manufacturer_id"
            :options="manufacturerOptions"
            placeholder="全部制造商"
            clearable
            filterable
          />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">库存状态（按可用量）</span>
          <NSelect
            v-model:value="filters.stock_status"
            :options="stockStatusOptions"
            placeholder="全部"
            clearable
          />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">标签</span>
          <NSelect
            v-model:value="filters.tag"
            :options="tagOptions"
            placeholder="全部标签"
            clearable
            filterable
          />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">封装</span>
          <NInput v-model:value="filters.package" placeholder="例如 0603、TO-247" clearable />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">档案状态</span>
          <NSelect
            v-model:value="filters.status"
            :options="statusOptions"
            placeholder="默认（不含归档）"
            clearable
          />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">库位（含子库位，有库存）</span>
          <NSelect
            v-model:value="filters.location_id"
            :options="locationOptions"
            placeholder="全部库位"
            clearable
            filterable
          />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">排序</span>
          <NSelect v-model:value="filters.sort" :options="sortOptions" />
        </div>
      </div>

      <div v-if="filters.category_id" style="margin-top: 12px">
        <div class="ps-row" style="margin-bottom: 6px">
          <span class="ps-field-label">参数范围筛选（按所选分类的数值参数）</span>
          <NButton size="tiny" secondary :disabled="!parameterDefs.length" @click="addParameterFilter">
            添加参数条件
          </NButton>
        </div>
        <div v-if="!parameterDefs.length" class="ps-muted">
          所选分类及上级分类没有可筛选的参数定义（至少需要一个分类）。
        </div>
        <div
          v-for="(row, index) in parameterFilters"
          :key="index"
          class="ps-row"
          style="margin-bottom: 6px"
        >
          <div style="min-width: 180px; flex: 1">
            <NSelect
              v-model:value="row.key"
              :options="parameterOptions"
              placeholder="参数"
              filterable
              @update:value="onParameterKeyChange(row)"
            />
          </div>
          <div style="width: 110px">
            <NInput v-model:value="row.min" placeholder="最小值" />
          </div>
          <div style="width: 110px">
            <NInput v-model:value="row.max" placeholder="最大值" />
          </div>
          <div style="width: 110px">
            <NSelect
              v-model:value="row.unit"
              :options="unitOptionsFor(row.key).map((unit) => ({ label: unit, value: unit }))"
              :placeholder="unitOptionsFor(row.key).length ? '单位' : '无单位'"
              :disabled="!unitOptionsFor(row.key).length"
              clearable
            />
          </div>
          <NButton size="small" quaternary type="error" @click="removeParameterFilter(index)">
            移除
          </NButton>
        </div>
        <div class="ps-muted">未选择分类时不会应用参数筛选；至少填写最小值或最大值之一。</div>
      </div>

      <div class="ps-row" style="margin-top: 14px">
        <NButton type="primary" :loading="loading" @click="search">查询</NButton>
        <NButton @click="reset">重置筛选</NButton>
        <div class="ps-toolbar-spacer" />
        <span class="ps-muted">当前页已选 {{ selectedCount }} 项</span>
        <NButton
          v-if="canEdit"
          :disabled="!selectedCount"
          secondary
          type="primary"
          @click="goBulkEdit"
        >
          批量编辑所选
        </NButton>
      </div>

      <div style="margin-top: 12px">
        <ErrorAlert :error="error" title="物料列表加载失败" />
      </div>

      <div class="ps-table-wrap" style="margin-top: 12px">
        <table class="ps-table">
          <thead>
            <tr>
              <th class="ps-check-cell">
                <input
                  type="checkbox"
                  class="ps-checkbox"
                  aria-label="选择当前页全部物料"
                  :checked="allChecked"
                  :disabled="!items.length"
                  @change="toggleAll(($event.target as HTMLInputElement).checked)"
                />
              </th>
              <th>内部编号</th>
              <th>名称</th>
              <th>分类</th>
              <th>制造商 / 型号</th>
              <th>封装</th>
              <th class="ps-num">可用库存</th>
              <th>库存状态</th>
              <th>标签</th>
              <th>状态</th>
              <th>更新时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="part in items" :key="part.id">
              <td class="ps-check-cell">
                <input
                  type="checkbox"
                  class="ps-checkbox"
                  :aria-label="`选择 ${part.internal_code}`"
                  :checked="selectedIds.includes(part.id)"
                  @change="toggleRow(part.id, ($event.target as HTMLInputElement).checked)"
                />
              </td>
              <td class="ps-nowrap">
                <RouterLink class="ps-link ps-mono" :to="{ name: 'part-detail', params: { id: part.id } }">
                  {{ part.internal_code }}
                </RouterLink>
              </td>
              <td class="ps-wrap">{{ part.name }}</td>
              <td>{{ part.category_path.join(' / ') }}</td>
              <td>
                <div>{{ part.manufacturer_name ?? '—' }}</div>
                <div class="ps-muted ps-mono">{{ part.mpn ?? '—' }}</div>
              </td>
              <td>{{ part.package ?? '—' }}</td>
              <td class="ps-num">{{ formatQuantity(part.available_stock, part.base_unit) }}</td>
              <td><StatusTag kind="stock" :value="part.stock_status" /></td>
              <td>
                <div v-if="part.tags.length" class="ps-tag-list">
                  <span v-for="tag in part.tags" :key="tag" class="ps-mono">{{ tag }}</span>
                </div>
                <span v-else class="ps-muted">—</span>
              </td>
              <td><StatusTag kind="part" :value="part.status" /></td>
              <td class="ps-nowrap ps-muted">{{ formatDateTime(part.updated_at) }}</td>
              <td class="ps-nowrap">
                <div class="ps-actions">
                  <RouterLink class="ps-link" :to="{ name: 'part-detail', params: { id: part.id } }">
                    查看
                  </RouterLink>
                  <RouterLink
                    v-if="canEdit"
                    class="ps-link"
                    :to="{ name: 'part-edit', params: { id: part.id } }"
                  >
                    编辑
                  </RouterLink>
                </div>
              </td>
            </tr>
            <tr v-if="!items.length">
              <td colspan="12">
                <div class="ps-empty">
                  {{ loading ? '加载中…' : error ? '加载失败，请重试' : '没有符合条件的物料' }}
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="ps-pagination">
        <NPagination
          :page="page"
          :page-size="pageSize"
          :item-count="total"
          :page-sizes="[10, 20, 50, 100]"
          show-size-picker
          @update:page="onPageChange"
          @update:page-size="onPageSizeChange"
        />
      </div>
    </div>
  </div>
</template>
