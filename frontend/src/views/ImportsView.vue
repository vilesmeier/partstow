<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NAlert,
  NButton,
  NCheckbox,
  NInput,
  NModal,
  NPagination,
  NSelect,
  useMessage,
} from 'naive-ui'
import { RouterLink, useRoute } from 'vue-router'

import { bomVersionsApi, categoriesApi, importsApi, projectsApi } from '@/api/endpoints'
import type {
  BomView,
  ImportCommitResponse,
  ImportJobView,
  ImportMode,
  ImportMatchField,
  ImportOptions,
  ImportPreviewResponse,
  ImportRowView,
  ImportType,
  ProjectDetail,
  ProjectView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import { useAuthStore } from '@/stores/auth'
import { useMetaStore } from '@/stores/meta'
import { formatDateTime, formatQuantity, importIssueLabel } from '@/utils/format'
import { parseBomImportRowData, type BomImportRowData } from '@/utils/workflow'

interface MappingRow {
  source: string
  target: string | null
}

interface ImportParameterTarget {
  key: string
  label: string
}

const PARTS_TARGET_FIELDS = [
  'internal_code',
  'name',
  'category_code',
  'manufacturer',
  'mpn',
  'package',
  'description',
  'base_unit',
  'quantity_scale',
  'min_stock',
  'tags',
  'status',
]
const PARTS_UPDATE_FIELDS = [
  'name',
  'manufacturer',
  'mpn',
  'package',
  'description',
  'min_stock',
  'tags',
  'status',
]
const OPENING_STOCK_TARGET_FIELDS = [
  'internal_code',
  'location_code',
  'lot_code',
  'quantity',
  'external_lot',
  'source',
  'received_at',
  'mfg_date',
  'expiry_date',
  'note',
  'reason',
]
const BOM_TARGET_FIELDS = [
  'internal_code',
  'mpn',
  'manufacturer',
  'name',
  'package',
  'designators',
  'quantity',
  'unit',
]

const FIELD_LABELS: Record<string, string> = {
  internal_code: '内部编号',
  name: '名称',
  category_code: '分类编码',
  manufacturer: '制造商',
  mpn: '制造商型号',
  package: '封装',
  description: '描述',
  base_unit: '计量单位',
  quantity_scale: '数量小数位',
  min_stock: '最低库存',
  tags: '标签',
  status: '状态',
  location_code: '库位编码',
  lot_code: '批次号',
  quantity: '数量',
  external_lot: '外部批号',
  source: '来源',
  received_at: '入库时间',
  mfg_date: '生产日期',
  expiry_date: '有效期',
  note: '备注',
  reason: '原因',
  designators: '位号',
  unit: '计量单位',
}

const ROW_PAGE_SIZE = 50

const auth = useAuthStore()
const meta = useMetaStore()
const message = useMessage()
const route = useRoute()

const canImportParts = computed(() => auth.hasPermission('material.edit'))
const canImportStock = computed(() => auth.hasPermission('inventory.write'))
const canImportBom = computed(() => auth.hasPermission('bom.write'))

const importTypeOptions = computed(() => {
  const options: { label: string; value: ImportType }[] = []
  if (canImportParts.value) options.push({ label: '物料档案（parts）', value: 'parts' })
  if (canImportStock.value) options.push({ label: '期初库存（opening_stock）', value: 'opening_stock' })
  if (canImportBom.value) options.push({ label: 'BOM 明细（bom）', value: 'bom' })
  return options
})

const importType = ref<ImportType>(
  canImportParts.value
    ? 'parts'
    : canImportStock.value
      ? 'opening_stock'
      : canImportBom.value
        ? 'bom'
        : 'parts',
)
const importMode = ref<ImportMode>('create')
const matchField = ref<ImportMatchField>('internal_code')
const updateFields = ref<string[]>([])

const file = ref<File | null>(null)
const fileInputKey = ref(0)

const mappingRows = ref<MappingRow[]>([])
const preview = ref<ImportPreviewResponse | null>(null)
const previewLoading = ref(false)
const previewError = ref<unknown>(null)
const onlyProblems = ref(false)
const rowPage = ref(1)
const selectedRows = ref<number[]>([])
const commitResult = ref<ImportCommitResponse | null>(null)
const commitError = ref<unknown>(null)
const committing = ref(false)

const jobs = ref<ImportJobView[]>([])
const jobsTotal = ref(0)
const jobsPage = ref(1)
const jobsPageSize = ref(10)
const jobsLoading = ref(false)
const jobsError = ref<unknown>(null)
const jobsType = ref<string | null>(null)
const jobsStatus = ref<string | null>(null)
const parameterTargets = ref<ImportParameterTarget[]>([])

const jobDetailOpen = ref(false)
const jobDetail = ref<ImportJobView | null>(null)
const jobDetailLoading = ref(false)
const jobDetailError = ref<unknown>(null)

const modeOptions = [
  { label: '仅新建（create）', value: 'create' },
  { label: '更新已有档案（update）', value: 'update' },
]
const matchFieldOptions = [
  { label: '内部编号（internal_code）', value: 'internal_code' },
  { label: '制造商 + 型号（manufacturer_mpn）', value: 'manufacturer_mpn' },
]
const jobsTypeOptions = [
  { label: '物料档案', value: 'parts' },
  { label: '期初库存', value: 'opening_stock' },
  { label: 'BOM 明细', value: 'bom' },
]
const jobsStatusOptions = [
  { label: '已预览', value: 'previewed' },
  { label: '已提交', value: 'committed' },
  { label: '失败', value: 'failed' },
]

const targetFields = computed(() =>
  importType.value === 'parts'
    ? PARTS_TARGET_FIELDS
    : importType.value === 'bom'
      ? BOM_TARGET_FIELDS
      : OPENING_STOCK_TARGET_FIELDS,
)

// BOM import target selectors: project -> BOM -> draft version
const bomProjects = ref<ProjectView[]>([])
const bomProjectsLoading = ref(false)
const bomProjectsError = ref<unknown>(null)
const bomProjectId = ref<string | null>(null)
const bomProject = ref<ProjectDetail | null>(null)
const bomProjectLoading = ref(false)
const bomProjectError = ref<unknown>(null)
const bomId = ref<string | null>(null)
const bomVersionId = ref<string | null>(null)
const bomPreselectError = ref<unknown>(null)
let bomProjectSequence = 0

const bomPreviewTarget = ref<{ projectId: string; bomId: string; versionId: string } | null>(null)

const bomProjectOptions = computed(() =>
  bomProjects.value.map((project) => ({
    label: `${project.code} · ${project.name}`,
    value: project.id,
  })),
)

const bomBomOptions = computed(() =>
  (bomProject.value?.boms ?? []).map((bom: BomView) => ({
    label: `${bom.code} · ${bom.name}（${bom.versions.length} 个版本）`,
    value: bom.id,
  })),
)

const selectedBom = computed<BomView | null>(
  () => bomProject.value?.boms.find((bom) => bom.id === bomId.value) ?? null,
)

const bomVersionOptions = computed(() =>
  (selectedBom.value?.versions ?? [])
    .filter((version) => version.state === 'draft')
    .map((version) => ({
      label: `${version.version}（草稿 · ${version.item_count} 项）`,
      value: version.id,
    })),
)

function fieldLabel(field: string): string {
  return FIELD_LABELS[field] ? `${FIELD_LABELS[field]}（${field}）` : field
}

const dynamicParameterTargets = computed(() => {
  if (importType.value !== 'parts' || importMode.value !== 'create') return []
  const targets = new Set<string>()
  for (const parameter of parameterTargets.value) {
    targets.add(`param:${parameter.key}`)
  }
  for (const target of Object.values(preview.value?.field_mapping ?? {})) {
    if (target.startsWith('param:')) targets.add(target)
  }
  for (const row of mappingRows.value) {
    if (row.target?.startsWith('param:')) targets.add(row.target)
  }
  return [...targets]
})

const mappingTargetOptions = computed(() =>
  [
    ...targetFields.value.map((field) => ({ label: fieldLabel(field), value: field })),
    ...dynamicParameterTargets.value.map((target) => ({
      label: parameterTargetLabel(target),
      value: target,
    })),
  ],
)

function parameterTargetLabel(target: string): string {
  const key = target.slice('param:'.length)
  const match = parameterTargets.value.find((parameter) => parameter.key === key)
  return match ? `分类参数 ${match.label}（${target}）` : `分类参数 ${key}（${target}）`
}

const updateFieldOptions = computed(() =>
  PARTS_UPDATE_FIELDS.map((field) => ({ label: fieldLabel(field), value: field })),
)

const mappingDirty = computed(() => {
  const current = preview.value
  if (!current) return false
  const next = mappingFromRows()
  const keys = new Set([...Object.keys(next), ...Object.keys(current.field_mapping)])
  for (const key of keys) {
    if ((next[key] ?? null) !== (current.field_mapping[key] ?? null)) return true
  }
  return false
})

const filteredRows = computed<ImportRowView[]>(() => {
  const rows = preview.value?.rows ?? []
  return onlyProblems.value ? rows.filter((row) => !row.can_commit || row.errors.length > 0 || row.warnings.length > 0) : rows
})

const rowPageCount = computed(() => Math.max(1, Math.ceil(filteredRows.value.length / ROW_PAGE_SIZE)))

const pagedRows = computed(() => {
  const start = (rowPage.value - 1) * ROW_PAGE_SIZE
  return filteredRows.value.slice(start, start + ROW_PAGE_SIZE)
})

const unavailableType = computed(
  () => {
    if (importType.value === 'parts') return !canImportParts.value
    if (importType.value === 'opening_stock') return !canImportStock.value
    return !canImportBom.value
  },
)

function mappingFromRows(): Record<string, string> {
  const result: Record<string, string> = {}
  for (const row of mappingRows.value) {
    if (row.source && row.target) result[row.source] = row.target
  }
  return result
}

function buildOptions(useMapping: boolean): ImportOptions {
  const options: ImportOptions = {
    field_mapping: useMapping ? mappingFromRows() : {},
    mode: importType.value === 'parts' ? importMode.value : 'create',
    match_field: importType.value === 'parts' ? matchField.value : 'internal_code',
    update_fields:
      importType.value === 'parts' && importMode.value === 'update' ? [...updateFields.value] : [],
  }
  if (importType.value === 'bom') options.bom_version_id = bomVersionId.value
  return options
}

function invalidatePreview(): void {
  preview.value = null
  previewError.value = null
  mappingRows.value = []
  selectedRows.value = []
  commitResult.value = null
  commitError.value = null
  onlyProblems.value = false
  rowPage.value = 1
  bomPreviewTarget.value = null
}

function onFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const chosen = input.files?.[0] ?? null
  file.value = chosen
  invalidatePreview()
}

function applyPreview(response: ImportPreviewResponse): void {
  preview.value = response
  mappingRows.value = response.columns.map((column) => ({
    source: column,
    target: response.field_mapping[column] ?? null,
  }))
  selectedRows.value = response.rows.filter((row) => row.can_commit).map((row) => row.row_number)
  onlyProblems.value = false
  rowPage.value = 1
  commitResult.value = null
  commitError.value = null
  if (
    response.import_type === 'bom' &&
    bomProjectId.value &&
    bomId.value &&
    bomVersionId.value
  ) {
    bomPreviewTarget.value = {
      projectId: bomProjectId.value,
      bomId: bomId.value,
      versionId: bomVersionId.value,
    }
  } else {
    bomPreviewTarget.value = null
  }
}

function validateBeforePreview(useMapping: boolean): boolean {
  if (!file.value) {
    message.warning('请先选择 CSV 或 XLSX 文件')
    return false
  }
  if (unavailableType.value) {
    message.warning('当前账号没有该类型导入所需的权限')
    return false
  }
  if (importType.value === 'bom' && !bomVersionId.value) {
    message.warning('请选择目标 BOM 的草稿版本')
    return false
  }
  if (importType.value === 'parts' && importMode.value === 'update' && updateFields.value.length === 0) {
    message.warning('更新模式需至少选择一个要更新的字段')
    return false
  }
  if (useMapping) {
    const targets = mappingRows.value.map((row) => row.target).filter((target): target is string => Boolean(target))
    if (!targets.length) {
      message.warning('请至少映射一个字段')
      return false
    }
    const duplicates = targets.filter((target, index) => targets.indexOf(target) !== index)
    if (duplicates.length) {
      message.warning(`目标字段重复映射：${[...new Set(duplicates)].map(fieldLabel).join('、')}`)
      return false
    }
  }
  return true
}

async function runPreview(useMapping: boolean): Promise<void> {
  if (!validateBeforePreview(useMapping)) return
  if (!file.value) return
  previewError.value = null
  previewLoading.value = true
  try {
    const response = await importsApi.preview(
      importType.value,
      file.value,
      buildOptions(useMapping),
    )
    applyPreview(response)
    message.success(`预览完成：有效 ${response.valid_rows} 行，无效 ${response.invalid_rows} 行`)
    void loadJobs(1)
  } catch (err) {
    previewError.value = err
  } finally {
    previewLoading.value = false
  }
}

function toggleRowSelection(rowNumber: number, checked: boolean): void {
  if (checked) {
    if (!selectedRows.value.includes(rowNumber)) {
      selectedRows.value = [...selectedRows.value, rowNumber]
    }
  } else {
    selectedRows.value = selectedRows.value.filter((number) => number !== rowNumber)
  }
}

function selectAllValid(): void {
  if (!preview.value) return
  selectedRows.value = preview.value.rows
    .filter((row) => row.can_commit)
    .map((row) => row.row_number)
}

function clearSelection(): void {
  selectedRows.value = []
}

async function commitSelected(): Promise<void> {
  commitError.value = null
  const current = preview.value
  if (!current) return
  if (commitResult.value) return
  if (mappingDirty.value) {
    message.warning('字段映射已修改，请先按当前映射重新预览')
    return
  }
  const rows = current.rows.filter((row) => selectedRows.value.includes(row.row_number))
  if (!rows.length) {
    message.warning('请至少选择一行有效记录')
    return
  }
  if (rows.some((row) => !row.can_commit)) {
    message.warning('所选行中包含无效记录，请先取消勾选')
    return
  }
  committing.value = true
  try {
    const result = await importsApi.commit(current.job_id, selectedRows.value)
    commitResult.value = result
    message.success(`导入已提交：应用 ${result.applied_rows} 行，失败 ${result.failed_rows} 行`)
    void loadJobs(1)
  } catch (err) {
    commitError.value = err
  } finally {
    committing.value = false
  }
}

function rowErrorLabels(row: ImportRowView): string[] {
  return row.errors.map(importIssueLabel)
}

function rowWarningLabels(row: ImportRowView): string[] {
  return row.warnings.map(importIssueLabel)
}

function rowDataText(row: ImportRowView): string {
  try {
    return JSON.stringify(row.data)
  } catch {
    return String(row.data)
  }
}

function mappingSummary(response: ImportPreviewResponse): { source: string; target: string }[] {
  return Object.entries(response.field_mapping).map(([source, target]) => ({ source, target }))
}

function jobPolicySummary(job: ImportJobView): string {
  const policy = job.policy_json as Partial<ImportOptions>
  const mode = policy.mode === 'update' ? '更新' : '新建'
  const parts = [`模式：${mode}`]
  if (policy.mode === 'update') {
    parts.push(`匹配：${policy.match_field === 'manufacturer_mpn' ? '制造商+型号' : '内部编号'}`)
    if (policy.update_fields?.length) {
      parts.push(`更新字段：${policy.update_fields.join('、')}`)
    }
  }
  if (policy.bom_version_id) {
    parts.push(`目标 BOM 版本：${String(policy.bom_version_id).slice(0, 8)}…`)
  }
  return parts.join('；')
}

function jobResultSummary(job: ImportJobView): string {
  const result = job.result_json as Record<string, unknown> | null
  if (!result) return '—'
  if (typeof result.applied_rows === 'number') {
    return `已应用 ${result.applied_rows} 行，失败 ${result.failed_rows ?? 0} 行`
  }
  if (typeof result.valid_rows === 'number') {
    return `有效 ${result.valid_rows} 行，无效 ${result.invalid_rows ?? 0} 行`
  }
  return '—'
}

async function loadJobs(nextPage = jobsPage.value): Promise<void> {
  jobsLoading.value = true
  jobsError.value = null
  try {
    const result = await importsApi.list({
      page: nextPage,
      page_size: jobsPageSize.value,
      import_type: jobsType.value ?? undefined,
      status: jobsStatus.value ?? undefined,
      sort: '-created_at',
    })
    jobs.value = result.items
    jobsTotal.value = result.total
    jobsPage.value = result.page
  } catch (err) {
    jobsError.value = err
    jobs.value = []
    jobsTotal.value = 0
  } finally {
    jobsLoading.value = false
  }
}

function searchJobs(): void {
  void loadJobs(1)
}

function resetJobFilters(): void {
  jobsType.value = null
  jobsStatus.value = null
  void loadJobs(1)
}

function onJobsPageChange(next: number): void {
  void loadJobs(next)
}

function onJobsPageSizeChange(size: number): void {
  jobsPageSize.value = size
  void loadJobs(1)
}

async function openJobDetail(job: ImportJobView): Promise<void> {
  jobDetailOpen.value = true
  jobDetail.value = null
  jobDetailError.value = null
  jobDetailLoading.value = true
  try {
    jobDetail.value = await importsApi.get(job.id)
  } catch (err) {
    jobDetailError.value = err
  } finally {
    jobDetailLoading.value = false
  }
}

function pretty(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function partLink(refId: string | null): string | null {
  if (!refId || preview.value?.import_type !== 'parts') return null
  return refId
}

function bomRowData(row: ImportRowView): BomImportRowData | null {
  return parseBomImportRowData(row.data)
}

function queryString(key: string): string | null {
  const value = route.query[key]
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

async function loadBomProjects(): Promise<void> {
  bomProjectsLoading.value = true
  bomProjectsError.value = null
  try {
    const page = await projectsApi.list({
      status: 'active',
      page: 1,
      page_size: 100,
      sort: 'code',
    })
    bomProjects.value = page.items
  } catch (err) {
    bomProjects.value = []
    bomProjectsError.value = err
  } finally {
    bomProjectsLoading.value = false
  }
}

async function loadBomProjectDetail(projectId: string): Promise<void> {
  const sequence = ++bomProjectSequence
  bomProjectLoading.value = true
  bomProjectError.value = null
  try {
    const detail = await projectsApi.get(projectId)
    if (sequence !== bomProjectSequence || bomProjectId.value !== projectId) return
    bomProject.value = detail
  } catch (err) {
    if (sequence !== bomProjectSequence || bomProjectId.value !== projectId) return
    bomProject.value = null
    bomProjectError.value = err
  } finally {
    if (sequence === bomProjectSequence) bomProjectLoading.value = false
  }
}

function onBomProjectChange(value: string | null): void {
  bomProjectId.value = value
  bomId.value = null
  bomVersionId.value = null
  bomProject.value = null
  bomProjectError.value = null
  if (value) void loadBomProjectDetail(value)
}

function onBomChange(value: string | null): void {
  bomId.value = value
  bomVersionId.value = null
}

function onBomVersionChange(value: string | null): void {
  bomVersionId.value = value
}

async function initializeFromQuery(): Promise<void> {
  if (queryString('import_type') !== 'bom' || !canImportBom.value) return
  importType.value = 'bom'
  await loadBomProjects()
  const versionId = queryString('bom_version_id')
  if (!versionId) return
  bomPreselectError.value = null
  try {
    const info = await bomVersionsApi.get(versionId)
    bomProjectId.value = info.project_id
    await loadBomProjectDetail(info.project_id)
    bomId.value = info.bom_id
    if (info.state === 'draft') {
      bomVersionId.value = info.id
    } else {
      message.warning('链接指向的 BOM 版本不是草稿版本，BOM 导入只能选择草稿版本')
    }
  } catch (err) {
    bomPreselectError.value = err
  }
}

watch(
  () => [importType.value, importMode.value, matchField.value, updateFields.value.join(',')],
  () => {
    if (importType.value !== 'parts') {
      if (importMode.value !== 'create') importMode.value = 'create'
      if (matchField.value !== 'internal_code') matchField.value = 'internal_code'
      if (updateFields.value.length > 0) updateFields.value = []
    }
    invalidatePreview()
  },
)

watch(
  () => importType.value,
  (type) => {
    file.value = null
    fileInputKey.value += 1
    if (type === 'bom' && !bomProjects.value.length && !bomProjectsLoading.value) {
      void loadBomProjects()
    }
  },
)

watch(
  () => [bomProjectId.value, bomId.value, bomVersionId.value],
  () => {
    if (importType.value === 'bom') {
      invalidatePreview()
      bomPreselectError.value = null
    }
  },
)

watch(onlyProblems, () => {
  rowPage.value = 1
})

onMounted(() => {
  void meta.ensureLoaded()
  void loadJobs(1)
  void initializeFromQuery()
  if (canImportParts.value) void loadParameterTargets()
})

async function loadParameterTargets(): Promise<void> {
  try {
    const categories = await categoriesApi.list()
    const found = new Map<string, string>()
    await Promise.all(
      categories.map(async (category) => {
        try {
          const definitions = await categoriesApi.parameters(category.id)
          for (const definition of definitions) {
            if (!found.has(definition.key)) found.set(definition.key, definition.label)
          }
        } catch {
          // A failing category should not block importing with the remaining mappings.
        }
      }),
    )
    parameterTargets.value = [...found.entries()]
      .map(([key, label]) => ({ key, label }))
      .sort((left, right) => left.label.localeCompare(right.label))
  } catch {
    parameterTargets.value = []
  }
}
</script>

<template>
  <div>
    <PageHeader
      title="导入"
      subtitle="上传 CSV / XLSX，先预览字段映射、有效/无效行与重复提示，再选择有效行提交。期初库存导入会生成正常入库流水；BOM 导入写入所选草稿版本，未匹配行保留后需在 BOM 明细中人工匹配。"
    />

    <NAlert
      v-if="!canImportParts && !canImportStock && !canImportBom"
      type="warning"
      :bordered="false"
    >
      当前账号没有导入权限（物料档案导入需要 material.edit，期初库存导入需要 inventory.write，BOM 导入需要 bom.write）。你仍可查看导入任务记录。
    </NAlert>

    <div
      v-if="canImportParts || canImportStock || canImportBom"
      class="ps-card"
      style="margin-top: 12px"
    >
      <div class="ps-section-title">
        <span>新建导入预览</span>
        <span class="ps-muted">
          单文件最多 {{ meta.importMaxRows }} 行，支持 .csv / .xlsx；数量以十进制字符串提交
        </span>
      </div>

      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label">导入类型</label>
          <NSelect
            v-model:value="importType"
            :options="importTypeOptions"
            :disabled="Boolean(commitResult) || committing"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">文件（CSV / XLSX）</label>
          <input
            :key="fileInputKey"
            type="file"
            class="ps-file-input"
            accept=".csv,.xlsx"
            @change="onFileChange"
          />
          <span v-if="file" class="ps-muted">已选择：{{ file.name }}</span>
        </div>
        <template v-if="importType === 'bom'">
          <div class="ps-field">
            <label class="ps-field-label">目标项目（仅启用项目）</label>
            <NSelect
              :value="bomProjectId"
              :options="bomProjectOptions"
              :loading="bomProjectsLoading"
              :disabled="Boolean(commitResult) || committing"
              placeholder="选择项目"
              filterable
              @update:value="onBomProjectChange"
            />
            <span v-if="bomProjectsError" class="ps-muted" style="color: var(--ps-danger)">
              项目选项加载失败
            </span>
          </div>
          <div class="ps-field">
            <label class="ps-field-label">目标 BOM</label>
            <NSelect
              :value="bomId"
              :options="bomBomOptions"
              :loading="bomProjectLoading"
              :disabled="!bomProjectId || Boolean(commitResult) || committing"
              placeholder="选择 BOM"
              filterable
              @update:value="onBomChange"
            />
            <span v-if="bomProjectError" class="ps-muted" style="color: var(--ps-danger)">
              项目 BOM 加载失败
            </span>
          </div>
          <div class="ps-field">
            <label class="ps-field-label">目标草稿版本（必填）</label>
            <NSelect
              :value="bomVersionId"
              :options="bomVersionOptions"
              :disabled="!bomId || Boolean(commitResult) || committing"
              placeholder="仅草稿版本可导入"
              @update:value="onBomVersionChange"
            />
          </div>
          <div v-if="bomProjectLoading" class="ps-field">
            <span class="ps-muted">正在加载项目 BOM…</span>
          </div>
          <div
            v-if="bomId && selectedBom && !bomVersionOptions.length"
            class="ps-field ps-span-2"
          >
            <div class="ps-hint-box" style="color: var(--ps-warning)">
              该 BOM 暂无草稿版本，BOM 导入只能写入草稿版本。请先
              <RouterLink
                class="ps-link"
                :to="{ name: 'bom-detail', params: { id: bomId } }"
              >
                前往 BOM 页面创建草稿版本
              </RouterLink>
              。
            </div>
          </div>
          <div v-if="bomPreselectError" class="ps-field ps-span-2">
            <ErrorAlert :error="bomPreselectError" title="预选目标版本失败" />
          </div>
          <div class="ps-field ps-span-2">
            <div class="ps-hint-box">
              BOM 导入映射字段：internal_code、mpn、manufacturer、name、package、designators、quantity、unit；
              必填 quantity，且至少映射一个标识字段（internal_code、mpn、name、designators）。
              精确匹配成功的行会关联物料；候选/未匹配行仍会保留在 BOM 中，提交后请到 BOM 明细人工确认，预览不会自动确认候选。
            </div>
          </div>
        </template>
        <template v-if="importType === 'parts'">
          <div class="ps-field">
            <label class="ps-field-label">处理模式</label>
            <NSelect v-model:value="importMode" :options="modeOptions" />
          </div>
          <template v-if="importMode === 'update'">
            <div class="ps-field">
              <label class="ps-field-label">匹配字段</label>
              <NSelect v-model:value="matchField" :options="matchFieldOptions" />
            </div>
            <div class="ps-field ps-span-2">
              <label class="ps-field-label">要更新的字段（至少一个）</label>
              <NSelect
                v-model:value="updateFields"
                :options="updateFieldOptions"
                multiple
                placeholder="选择允许被覆盖的字段"
              />
            </div>
          </template>
        </template>
      </div>
      <div class="ps-muted" style="margin-top: 8px">
        默认按文件表头自动识别字段映射；也可先使用自动映射生成预览，再在下方调整为“源列 → 目标字段”后重新预览。
        物料创建模式下，表头与分类参数 key 相同的列会自动映射为 <code>param:&lt;key&gt;</code>；已识别的参数列也会出现在目标字段下拉中。
      </div>
      <div class="ps-actions" style="margin-top: 12px">
        <NButton type="primary" :loading="previewLoading" @click="runPreview(false)">
          {{ preview ? '按自动映射重新预览' : '生成预览' }}
        </NButton>
        <span v-if="unavailableType" class="ps-muted">当前账号没有该类型导入所需的权限。</span>
      </div>
      <div v-if="previewError" style="margin-top: 12px">
        <ErrorAlert :error="previewError" title="预览失败" />
      </div>
    </div>

    <div v-if="preview" class="ps-card">
      <div class="ps-section-title">
        <span>字段映射（源列 → 目标字段）</span>
        <span class="ps-muted">共 {{ preview.columns.length }} 列</span>
      </div>
      <div class="ps-table-wrap">
        <table class="ps-table ps-map-table">
          <thead>
            <tr>
              <th>文件源列</th>
              <th>目标字段</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in mappingRows" :key="row.source">
              <td class="ps-mono">{{ row.source }}</td>
              <td>
                <NSelect
                  v-model:value="row.target"
                  :options="mappingTargetOptions"
                  placeholder="不映射"
                  clearable
                  filterable
                  size="small"
                  :disabled="Boolean(commitResult) || committing"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="ps-actions" style="margin-top: 10px">
        <NButton
          :loading="previewLoading"
          :disabled="Boolean(commitResult) || committing"
          @click="runPreview(true)"
        >
          按当前映射重新预览
        </NButton>
        <span v-if="mappingDirty" class="ps-muted" style="color: var(--ps-warning)">
          映射已修改但尚未预览，预览结果与提交按钮将与旧映射不一致。
        </span>
      </div>

      <div class="ps-two-col" style="margin-top: 14px">
        <div>
          <div class="ps-muted">导入类型 / 模式</div>
          <div class="ps-row" style="margin-top: 4px">
            <StatusTag kind="importType" :value="preview.import_type" />
            <span class="ps-hint-box">
              {{ preview.mode === 'update' ? '更新已有档案' : '仅新建' }} ·
              匹配字段 {{ preview.match_field === 'manufacturer_mpn' ? '制造商 + 型号' : '内部编号' }}
              <template v-if="preview.update_fields.length">
                · 更新字段：{{ preview.update_fields.join('、') }}
              </template>
            </span>
          </div>
        </div>
        <div>
          <div class="ps-muted">必填字段（已映射校验）</div>
          <div class="ps-row" style="margin-top: 4px">
            <span v-for="field in preview.required_fields" :key="field" class="ps-hint-box">
              {{ FIELD_LABELS[field] ?? field }}
            </span>
          </div>
        </div>
      </div>
      <div class="ps-muted" style="margin-top: 10px">
        已映射字段：{{ mappingSummary(preview).map((item) => `${item.source} → ${FIELD_LABELS[item.target] ?? item.target}`).join('；') || '—' }}
      </div>
      <div v-if="preview.unmapped_columns.length" class="ps-muted" style="margin-top: 4px">
        未映射的列（不会导入）：{{ preview.unmapped_columns.join('、') }}
      </div>

      <NAlert
        v-if="preview.duplicate_file_warning"
        type="warning"
        :bordered="false"
        title="重复文件提示"
        style="margin-top: 12px"
      >
        检测到相同内容的文件此前已用于导入预览或提交。请确认是否需要重复导入，避免重复建立档案或期初库存。
      </NAlert>

      <div class="ps-grid-cards" style="margin-top: 14px">
        <div class="ps-stat">
          <div class="ps-stat-label">文件总行数</div>
          <div class="ps-stat-value">{{ preview.total_rows }}</div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">有效行</div>
          <div class="ps-stat-value" style="color: var(--ps-success)">{{ preview.valid_rows }}</div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">无效行</div>
          <div class="ps-stat-value" style="color: var(--ps-danger)">{{ preview.invalid_rows }}</div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">已选择待提交</div>
          <div class="ps-stat-value">{{ selectedRows.length }}</div>
        </div>
      </div>

      <div class="ps-section-title" style="margin-top: 16px">
        <span>逐行预览与选择</span>
        <div class="ps-row">
          <NCheckbox v-model:checked="onlyProblems">仅显示无效或告警行</NCheckbox>
        </div>
      </div>

      <div class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr>
              <th class="ps-check-cell"></th>
              <th>行号</th>
              <th>处理</th>
              <th>解析后的数据</th>
              <th>错误 / 警告</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in pagedRows"
              :key="row.row_number"
              :class="{ 'ps-row-error': row.action === 'error' }"
            >
              <td class="ps-check-cell">
                <input
                  type="checkbox"
                  class="ps-checkbox"
                  :aria-label="`选择第 ${row.row_number} 行`"
                  :checked="selectedRows.includes(row.row_number)"
                  :disabled="!row.can_commit || Boolean(commitResult) || committing"
                  @change="toggleRowSelection(row.row_number, ($event.target as HTMLInputElement).checked)"
                />
              </td>
              <td class="ps-mono">{{ row.row_number }}</td>
              <td><StatusTag kind="importAction" :value="row.action" /></td>
              <td class="ps-wrap">
                <template v-if="preview.import_type === 'bom'">
                  <div v-if="bomRowData(row)">
                    <div>
                      <span class="ps-muted">位号：</span>
                      {{ bomRowData(row)?.designators || '—' }}
                      <span class="ps-muted"> · 数量：</span>
                      {{ formatQuantity(bomRowData(row)?.quantity, bomRowData(row)?.unit) }}
                    </div>
                    <div v-if="bomRowData(row)?.part_id">
                      <span class="ps-muted">自动匹配物料：</span>
                      <RouterLink
                        class="ps-link ps-mono"
                        :to="{
                          name: 'part-detail',
                          params: { id: bomRowData(row)?.part_id as string },
                        }"
                      >
                        {{ bomRowData(row)?.part_id }}…
                      </RouterLink>
                    </div>
                    <div
                      v-if="
                        bomRowData(row)?.raw_internal_code ||
                        bomRowData(row)?.raw_mpn ||
                        bomRowData(row)?.raw_manufacturer ||
                        bomRowData(row)?.raw_name ||
                        bomRowData(row)?.raw_package
                      "
                      class="ps-muted"
                    >
                      原始：
                      <span v-if="bomRowData(row)?.raw_internal_code">
                        编号 {{ bomRowData(row)?.raw_internal_code }}
                      </span>
                      <span v-if="bomRowData(row)?.raw_mpn">
                        · 型号 {{ bomRowData(row)?.raw_mpn }}
                      </span>
                      <span v-if="bomRowData(row)?.raw_manufacturer">
                        · 制造商 {{ bomRowData(row)?.raw_manufacturer }}
                      </span>
                      <span v-if="bomRowData(row)?.raw_name">
                        · 名称 {{ bomRowData(row)?.raw_name }}
                      </span>
                      <span v-if="bomRowData(row)?.raw_package">
                        · 封装 {{ bomRowData(row)?.raw_package }}
                      </span>
                    </div>
                    <div
                      v-if="(bomRowData(row)?.candidates?.length ?? 0) > 0"
                      style="margin-top: 4px"
                    >
                      <div class="ps-muted">候选物料（预览不确认，提交后到 BOM 明细人工匹配）：</div>
                      <div
                        v-for="candidate in bomRowData(row)?.candidates ?? []"
                        :key="candidate.part_id"
                        class="ps-muted"
                      >
                        <span class="ps-mono">{{ candidate.internal_code }}</span>
                        · {{ candidate.name }}
                        <template v-if="candidate.manufacturer_name || candidate.mpn">
                          · {{ candidate.manufacturer_name ?? '—' }} / {{ candidate.mpn ?? '—' }}
                        </template>
                      </div>
                    </div>
                    <div
                      v-else-if="!bomRowData(row)?.part_id"
                      class="ps-muted"
                      style="margin-top: 4px"
                    >
                      无候选物料，导入后保留为未匹配行。
                    </div>
                  </div>
                  <pre v-else class="ps-pre" style="max-height: 110px">{{ rowDataText(row) }}</pre>
                </template>
                <pre v-else class="ps-pre" style="max-height: 110px">{{ rowDataText(row) }}</pre>
              </td>
              <td class="ps-wrap">
                <div v-for="text in rowErrorLabels(row)" :key="`e-${text}`" style="color: var(--ps-danger)">
                  {{ text }}
                </div>
                <div v-for="text in rowWarningLabels(row)" :key="`w-${text}`" style="color: var(--ps-warning)">
                  {{ text }}
                </div>
                <span v-if="!row.errors.length && !row.warnings.length" class="ps-muted">—</span>
              </td>
            </tr>
            <tr v-if="!pagedRows.length">
              <td colspan="5"><div class="ps-empty">没有符合当前筛选的行</div></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="ps-pagination">
        <NPagination
          :page="rowPage"
          :page-size="ROW_PAGE_SIZE"
          :item-count="filteredRows.length"
          @update:page="(value: number) => (rowPage = value)"
        />
      </div>

      <div class="ps-actions" style="margin-top: 10px">
        <NButton
          size="small"
          :disabled="Boolean(commitResult) || committing"
          @click="selectAllValid"
        >
          全选全部有效行（{{ preview.valid_rows }}）
        </NButton>
        <NButton
          size="small"
          :disabled="Boolean(commitResult) || committing"
          @click="clearSelection"
        >
          清除选择
        </NButton>
        <div class="ps-toolbar-spacer" />
        <NButton
          type="primary"
          :loading="committing"
          :disabled="Boolean(commitResult) || mappingDirty || selectedRows.length === 0"
          @click="commitSelected"
        >
          提交选中的 {{ selectedRows.length }} 行
        </NButton>
      </div>
      <div v-if="mappingDirty && !commitResult" class="ps-muted" style="margin-top: 6px">
        请先点击“按当前映射重新预览”，再提交。
      </div>
      <div v-if="commitError" style="margin-top: 12px">
        <ErrorAlert :error="commitError" title="提交导入失败" />
      </div>
    </div>

    <div v-if="commitResult" class="ps-card">
      <div class="ps-section-title">
        <span>提交结果</span>
        <span class="ps-muted">
          已应用 {{ commitResult.applied_rows }} 行 · 失败 {{ commitResult.failed_rows }} 行
        </span>
      </div>
      <NAlert
        v-if="commitResult.import_type === 'bom' && bomPreviewTarget"
        type="info"
        :bordered="false"
        title="BOM 导入已提交"
        style="margin-bottom: 12px"
      >
        未匹配或仅匹配到候选的 BOM 行已原样保留在目标版本中，导入不会自动确认候选。
        请前往 BOM 版本明细中人工匹配：
        <RouterLink
          class="ps-link"
          :to="{
            name: 'bom-detail',
            params: { id: bomPreviewTarget.bomId },
            query: { version: bomPreviewTarget.versionId },
          }"
        >
          打开目标 BOM 版本
        </RouterLink>
        。
      </NAlert>
      <div class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr>
              <th>行号</th>
              <th>结果</th>
              <th>关联记录</th>
              <th>信息</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in commitResult.rows" :key="row.row_number">
              <td class="ps-mono">{{ row.row_number }}</td>
              <td><StatusTag kind="rowResult" :value="row.status" /></td>
              <td>
                <RouterLink
                  v-if="partLink(row.ref_id)"
                  class="ps-link ps-mono"
                  :to="{ name: 'part-detail', params: { id: row.ref_id as string } }"
                >
                  {{ row.ref_id }}
                </RouterLink>
                <span v-else class="ps-mono">{{ row.ref_id ?? '—' }}</span>
              </td>
              <td>{{ row.message ?? '—' }}</td>
            </tr>
            <tr v-if="!commitResult.rows.length">
              <td colspan="4"><div class="ps-empty">没有提交任何行</div></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="ps-card">
      <div class="ps-section-title">
        <span>导入任务记录</span>
        <div class="ps-row">
          <NSelect
            v-model:value="jobsType"
            :options="jobsTypeOptions"
            placeholder="全部类型"
            clearable
            size="small"
            style="width: 150px"
          />
          <NSelect
            v-model:value="jobsStatus"
            :options="jobsStatusOptions"
            placeholder="全部状态"
            clearable
            size="small"
            style="width: 140px"
          />
          <NButton size="small" type="primary" :loading="jobsLoading" @click="searchJobs">
            查询
          </NButton>
          <NButton size="small" @click="resetJobFilters">重置</NButton>
        </div>
      </div>
      <ErrorAlert :error="jobsError" title="导入任务加载失败" />
      <div class="ps-table-wrap" style="margin-top: 8px">
        <table class="ps-table">
          <thead>
            <tr>
              <th>创建时间</th>
              <th>类型</th>
              <th>状态</th>
              <th>文件名</th>
              <th>策略</th>
              <th>结果摘要</th>
              <th>提交时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="job in jobs" :key="job.id">
              <td class="ps-nowrap">{{ formatDateTime(job.created_at) }}</td>
              <td><StatusTag kind="importType" :value="job.type" /></td>
              <td><StatusTag kind="importStatus" :value="job.status" /></td>
              <td class="ps-wrap">{{ job.original_filename }}</td>
              <td>{{ jobPolicySummary(job) }}</td>
              <td>{{ jobResultSummary(job) }}</td>
              <td class="ps-nowrap">{{ formatDateTime(job.committed_at) }}</td>
              <td class="ps-nowrap">
                <button type="button" class="ps-link" @click="openJobDetail(job)">查看详情</button>
              </td>
            </tr>
            <tr v-if="!jobs.length">
              <td colspan="8">
                <div class="ps-empty">{{ jobsLoading ? '加载中…' : '暂无导入任务' }}</div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="ps-pagination">
        <NPagination
          :page="jobsPage"
          :page-size="jobsPageSize"
          :item-count="jobsTotal"
          :page-sizes="[10, 20, 50]"
          show-size-picker
          @update:page="onJobsPageChange"
          @update:page-size="onJobsPageSizeChange"
        />
      </div>
    </div>

    <NModal
      v-model:show="jobDetailOpen"
      preset="card"
      title="导入任务详情"
      :style="{ width: 'min(760px, calc(100vw - 24px))' }"
    >
      <div v-if="jobDetailLoading" class="ps-empty">加载中…</div>
      <ErrorAlert v-else-if="jobDetailError" :error="jobDetailError" title="任务详情加载失败" />
      <div v-else-if="jobDetail" class="ps-stack" style="gap: 12px">
        <dl class="ps-kv">
          <dt>任务 ID</dt>
          <dd class="ps-mono">{{ jobDetail.id }}</dd>
          <dt>文件名</dt>
          <dd>{{ jobDetail.original_filename }}</dd>
          <dt>类型 / 状态</dt>
          <dd>
            <StatusTag kind="importType" :value="jobDetail.type" />
            <StatusTag kind="importStatus" :value="jobDetail.status" />
          </dd>
          <dt>源文件摘要</dt>
          <dd class="ps-mono">{{ jobDetail.source_hash }}</dd>
          <dt>创建 / 提交时间</dt>
          <dd>{{ formatDateTime(jobDetail.created_at) }} / {{ formatDateTime(jobDetail.committed_at) }}</dd>
        </dl>
        <div>
          <div class="ps-section-title"><span>导入策略（policy_json）</span></div>
          <pre class="ps-pre">{{ pretty(jobDetail.policy_json) }}</pre>
        </div>
        <div>
          <div class="ps-section-title"><span>结果（result_json）</span></div>
          <pre class="ps-pre" style="max-height: 360px">{{ pretty(jobDetail.result_json) }}</pre>
        </div>
      </div>
    </NModal>
  </div>
</template>
