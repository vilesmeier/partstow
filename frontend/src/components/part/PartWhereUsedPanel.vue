<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NButton, NPagination, NSelect } from 'naive-ui'
import { RouterLink } from 'vue-router'

import { exportUrl, partsApi, projectsApi } from '@/api/endpoints'
import type { BomPathStepView, ProjectView, WhereUsedView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { formatQuantity } from '@/utils/format'

const props = defineProps<{ partId: string }>()

const loading = ref(false)
const error = ref<unknown>(null)
const sheetError = ref<unknown>(null)
const items = ref<WhereUsedView[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const projects = ref<ProjectView[]>([])

const projectId = ref<string | null>(null)
const state = ref<string | null>(null)
const bomType = ref<string | null>(null)
const versionScope = ref<string | null>(null)
const referenceScope = ref<string | null>(null)
const includeSubassemblies = ref(true)

const projectOptions = computed(() =>
  projects.value.map((project) => ({
    label: `${project.code} · ${project.name}`,
    value: project.id,
  })),
)

const stateOptions = [
  { label: '草稿', value: 'draft' },
  { label: '已发布', value: 'released' },
  { label: '已归档', value: 'archived' },
]
const bomTypeOptions = [
  { label: 'PCB', value: 'pcb' },
  { label: '单板', value: 'board' },
  { label: '模块', value: 'module' },
  { label: '整机', value: 'system' },
  { label: '通用', value: 'generic' },
]
const versionScopeOptions = [
  { label: '全部版本', value: 'all' },
  { label: '仅当前版本', value: 'current' },
  { label: '仅历史版本', value: 'history' },
]
const referenceScopeOptions = [
  { label: '全部引用', value: 'all' },
  { label: '仅直接引用', value: 'direct' },
  { label: '仅间接引用', value: 'indirect' },
]

const csvHref = computed(() => whereUsedExportUrl('csv'))
const xlsxHref = computed(() => whereUsedExportUrl('xlsx'))

function whereUsedExportUrl(format: 'csv' | 'xlsx'): string {
  return exportUrl('where-used', {
    part_id: props.partId,
    project_id: projectId.value ?? undefined,
    state: state.value ?? undefined,
    bom_type: bomType.value ?? undefined,
    version_scope: versionScope.value ?? undefined,
    reference_scope: referenceScope.value ?? undefined,
    include_subassemblies: includeSubassemblies.value,
    format,
  })
}

function pathLabel(path: BomPathStepView[]): string {
  return path
    .map((step) => `${step.bom_code}@${step.version}[${step.designators || '—'}]`)
    .join(' → ')
}

async function loadProjects(): Promise<void> {
  sheetError.value = null
  try {
    const pageResult = await projectsApi.list({ page: 1, page_size: 100, sort: 'code' })
    projects.value = pageResult.items
  } catch (err) {
    sheetError.value = err
    projects.value = []
  }
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const result = await partsApi.whereUsed(props.partId, {
      page: page.value,
      page_size: pageSize,
      project_id: projectId.value ?? undefined,
      state: state.value ?? undefined,
      bom_type: bomType.value ?? undefined,
      version_scope: versionScope.value ?? undefined,
      reference_scope: referenceScope.value ?? undefined,
      include_subassemblies: includeSubassemblies.value,
    })
    items.value = result.items
    total.value = result.total
  } catch (err) {
    error.value = err
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function reloadFirstPage(): void {
  page.value = 1
  void load()
}

function onPage(next: number): void {
  page.value = next
  void load()
}

watch(() => props.partId, reloadFirstPage)
watch(
  [projectId, state, bomType, versionScope, referenceScope, includeSubassemblies],
  reloadFirstPage,
)

onMounted(() => {
  void loadProjects()
  void load()
})
</script>

<template>
  <div class="ps-card">
    <div class="ps-section-title">
      <span>Where-used 反向引用</span>
      <div class="ps-row">
        <NButton size="small" tag="a" :href="csvHref" secondary>导出 CSV</NButton>
        <NButton size="small" tag="a" :href="xlsxHref" secondary>导出 XLSX</NButton>
      </div>
    </div>
    <ErrorAlert :error="sheetError" title="项目选项加载失败" style="margin-bottom: 8px" />
    <div class="ps-toolbar">
      <div class="ps-field" style="min-width: 220px">
        <label class="ps-field-label">根项目（按使用位置筛选）</label>
        <NSelect
          v-model:value="projectId"
          :options="projectOptions"
          clearable
          filterable
          placeholder="全部项目"
        />
      </div>
      <div class="ps-field" style="min-width: 150px">
        <label class="ps-field-label">根版本状态</label>
        <NSelect
          v-model:value="state"
          :options="stateOptions"
          clearable
          placeholder="全部状态"
        />
      </div>
      <div class="ps-field" style="min-width: 130px">
        <label class="ps-field-label">BOM 类型</label>
        <NSelect v-model:value="bomType" :options="bomTypeOptions" clearable placeholder="全部类型" />
      </div>
      <div class="ps-field" style="min-width: 140px">
        <label class="ps-field-label">版本范围</label>
        <NSelect v-model:value="versionScope" :options="versionScopeOptions" clearable placeholder="全部" />
      </div>
      <div class="ps-field" style="min-width: 140px">
        <label class="ps-field-label">引用范围</label>
        <NSelect v-model:value="referenceScope" :options="referenceScopeOptions" clearable placeholder="全部" />
      </div>
      <label class="ps-row" style="gap: 6px; cursor: pointer; padding-top: 22px">
        <input v-model="includeSubassemblies" type="checkbox" class="ps-checkbox" />
        <span>包含经子 BOM 的间接引用</span>
      </label>
    </div>
    <ErrorAlert :error="error" title="Where-used 查询失败" style="margin-top: 10px" />
    <div v-if="loading && !items.length" class="ps-empty">加载中…</div>
    <div v-else-if="items.length" class="ps-table-wrap" style="margin-top: 10px">
      <table class="ps-table">
        <thead>
          <tr>
            <th>根项目</th>
            <th>根 BOM / 版本</th>
            <th>根状态</th>
            <th>版本 / 类型</th>
            <th>引用位号</th>
            <th class="ps-num">行数量</th>
            <th class="ps-num">单台用量</th>
            <th>DNP</th>
            <th>层级 / 路径</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="entry in items" :key="`${entry.bom_version_id}-${entry.bom_item_id}-${entry.path.map((step) => step.bom_item_id).join('-')}`">
            <td>
              <RouterLink
                class="ps-link ps-mono"
                :to="{ name: 'project-detail', params: { id: entry.project_id } }"
              >
                {{ entry.project_code }}
              </RouterLink>
              <div class="ps-muted">{{ entry.project_name }}</div>
            </td>
            <td>
              <RouterLink
                class="ps-link"
                :to="{
                  name: 'bom-detail',
                  params: { id: entry.bom_id },
                  query: { version: entry.bom_version_id },
                }"
              >
                {{ entry.bom_code }} · {{ entry.bom_name }} / {{ entry.version }}
              </RouterLink>
            </td>
            <td>
              <StatusTag kind="bomVersion" :value="entry.state" />
              <StatusTag v-if="entry.is_current_version" kind="custom" value="当前版本" />
            </td>
            <td class="ps-wrap">
              <div>{{ entry.bom_type }}</div>
              <div class="ps-muted">{{ entry.is_current_version ? '当前版本' : '历史/非当前版本' }}</div>
            </td>
            <td class="ps-wrap">
              <div class="ps-mono">{{ entry.designators || '—' }}</div>
              <div class="ps-muted">
                {{ entry.direct ? '直接引用' : `经 ${entry.level - 1} 级子 BOM` }}
              </div>
              <StatusTag v-if="!entry.enabled" kind="custom" value="停用" />
            </td>
            <td class="ps-num">{{ formatQuantity(entry.quantity, entry.unit) }}</td>
            <td class="ps-num">
              <template v-if="entry.per_root_quantity">
                {{ formatQuantity(entry.per_root_quantity, entry.base_unit) }}
              </template>
              <span v-else class="ps-muted">{{ entry.quantity_issue || '—' }}</span>
            </td>
            <td>
              <StatusTag v-if="entry.dnp" kind="custom" value="DNP" />
              <span v-else class="ps-muted">—</span>
            </td>
            <td class="ps-wrap ps-muted">{{ pathLabel(entry.path) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-else class="ps-empty">该物料尚未被任何 BOM 引用</div>
    <div v-if="total > pageSize" class="ps-row" style="justify-content: flex-end; margin-top: 10px">
      <NPagination
        :page="page"
        :page-count="Math.ceil(total / pageSize)"
        :page-size="pageSize"
        @update:page="onPage"
      />
    </div>
  </div>
</template>
