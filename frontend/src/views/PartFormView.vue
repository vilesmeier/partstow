<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NAlert,
  NAutoComplete,
  NButton,
  NDynamicTags,
  NInput,
  NModal,
  NSelect,
  NSpin,
  NTag,
  useMessage,
} from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { categoriesApi, directoryApi, externalApi, partsApi } from '@/api/endpoints'
import type {
  AiPartCandidateResult,
  DuplicateCandidateView,
  ExternalCandidate,
  ManufacturerView,
  ParameterMapping,
  ParameterDefinitionView,
  ParameterValueInput,
  PartCreate,
  PartDetail,
  PartUpdate,
} from '@/api/types'
import CategoryTreeSelect from '@/components/CategoryTreeSelect.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import ExternalCandidateSearch from '@/components/external/ExternalCandidateSearch.vue'
import AiPartCandidatePanel from '@/components/part/AiPartCandidatePanel.vue'
import { useMetaStore } from '@/stores/meta'
import { apiErrorCode } from '@/utils/errors'
import { formatDateTime } from '@/utils/format'

interface ParameterEntry {
  value: string
  unit: string | null
}

const route = useRoute()
const router = useRouter()
const message = useMessage()
const meta = useMetaStore()

const isEdit = computed(() => route.name === 'part-edit')
const initialSupplierSku = computed(() =>
  !isEdit.value && typeof route.query.supplier_sku === 'string'
    ? route.query.supplier_sku
    : '',
)
const partId = computed(() => String(route.params.id ?? ''))

const form = reactive({
  internal_code: '',
  name: '',
  category_id: null as string | null,
  manufacturer_id: null as string | null,
  mpn: '',
  package: '',
  description: '',
  base_unit: '',
  quantity_scale: 0,
  min_stock: '',
  tags: [] as string[],
  status: 'active' as 'active' | 'inactive',
})

const original = ref<PartDetail | null>(null)
const revision = ref(1)
const loading = ref(false)
const saving = ref(false)
const loadError = ref<unknown>(null)
const saveError = ref<unknown>(null)
const paramError = ref<unknown>(null)
const paramLoading = ref(false)
const parameterDefs = ref<ParameterDefinitionView[]>([])
const paramValues = ref<Record<string, ParameterEntry>>({})
const manufacturers = ref<ManufacturerView[]>([])
const duplicateCandidates = ref<DuplicateCandidateView[]>([])
const duplicateLoading = ref(false)
const duplicateError = ref<unknown>(null)

const externalSearchOpen = ref(false)
const externalCandidate = ref<ExternalCandidate | null>(null)
const externalMappings = ref<ParameterMapping[]>([])
const externalMappingLoading = ref(false)
const externalMappingError = ref<unknown>(null)
const externalSelectedParams = ref<number[]>([])
const externalFieldSelection = reactive({
  name: true,
  mpn: true,
  package: true,
  description: true,
  manufacturer: true,
})
const externalApplyMessage = ref('')
const aiSourceJobId = ref<string | null>(null)
const aiAppliedFields = ref<string[]>([])

const isArchived = computed(() => original.value?.status === 'archived')
const isRevisionConflict = computed(
  () => apiErrorCode(saveError.value) === 'part_revision_conflict',
)

const quantityScaleOptions = Array.from({ length: 10 }, (_, index) => ({
  label: `${index} 位小数`,
  value: index,
}))

const statusOptions = [
  { label: '启用', value: 'active' },
  { label: '停用', value: 'inactive' },
]

const manufacturerOptions = computed(() =>
  manufacturers.value.map((item) => ({
    label: item.status === 'active' ? item.name : `${item.name}（已停用）`,
    value: item.id,
  })),
)

const baseUnitOptions = computed(() =>
  meta.inventoryUnitSuggestions.map((unit) => ({ label: unit, value: unit })),
)

function normalizePartyName(value: string | null | undefined): string {
  return (value ?? '')
    .normalize('NFKC')
    .trim()
    .replace(/\s+/g, ' ')
    .toLowerCase()
}

function safeExternalUrl(value: string | null): string | null {
  if (!value) return null
  return /^https?:\/\//i.test(value) ? value : null
}

const externalMappingStatusLabels: Record<string, string> = {
  ready: '可映射',
  not_mapped: '无对应参数',
  unit_unknown: '单位缺失',
  unit_incompatible: '单位冲突',
  type_mismatch: '类型不匹配',
  precision_overflow: '精度超限',
  value_not_allowed: '值不符合约束',
  empty_external_value: '外部值为空',
}

const matchingManufacturer = computed<ManufacturerView | null>(() => {
  const name = externalCandidate.value?.manufacturer
  if (!name) return null
  return (
    manufacturers.value.find(
      (item) =>
        item.status === 'active' &&
        normalizePartyName(item.name) === normalizePartyName(name),
    ) ?? null
  )
})

const readyExternalMappings = computed(() =>
  externalMappings.value.filter((mapping) => mapping.selectable),
)

const selectedExternalFieldCount = computed(() => {
  const candidate = externalCandidate.value
  if (!candidate) return 0
  let count = 0
  if (externalFieldSelection.name && candidate.name) count += 1
  if (externalFieldSelection.mpn && candidate.mpn) count += 1
  if (externalFieldSelection.package && candidate.package) count += 1
  if (externalFieldSelection.description && candidate.description) count += 1
  if (
    externalFieldSelection.manufacturer &&
    candidate.manufacturer &&
    matchingManufacturer.value
  ) {
    count += 1
  }
  return count
})

function openExternalSearch(): void {
  externalSearchOpen.value = true
}

function clearExternalCandidate(): void {
  externalCandidate.value = null
  externalMappings.value = []
  externalSelectedParams.value = []
  externalMappingError.value = null
  externalApplyMessage.value = ''
  externalSearchOpen.value = false
}

async function refreshExternalMappings(resetSelection = true): Promise<void> {
  externalMappingError.value = null
  const candidate = externalCandidate.value
  if (resetSelection) externalSelectedParams.value = []
  externalMappings.value = []
  if (!candidate?.snapshot_id || !form.category_id) {
    externalMappingLoading.value = false
    return
  }
  externalMappingLoading.value = true
  try {
    const mapped = await externalApi.mapParameters({
      snapshot_id: candidate.snapshot_id,
      category_id: form.category_id,
    })
    externalMappings.value = mapped.parameters
    if (resetSelection) {
      externalSelectedParams.value = mapped.parameters
        .filter((mapping) => mapping.selectable && mapping.equal !== true)
        .map((mapping) => mapping.candidate_index)
    }
  } catch (err) {
    externalMappingError.value = err
    externalMappings.value = []
  } finally {
    externalMappingLoading.value = false
  }
}

function onExternalCandidateSelected(candidate: ExternalCandidate): void {
  externalCandidate.value = candidate
  externalFieldSelection.name = true
  externalFieldSelection.mpn = true
  externalFieldSelection.package = true
  externalFieldSelection.description = true
  externalFieldSelection.manufacturer = true
  externalApplyMessage.value = ''
  externalSearchOpen.value = false
  void refreshExternalMappings(true)
}

function toggleExternalParam(index: number, selectable: boolean): void {
  if (!selectable) return
  const current = externalSelectedParams.value
  externalSelectedParams.value = current.includes(index)
    ? current.filter((item) => item !== index)
    : [...current, index]
}

function applyExternalCandidate(): void {
  const candidate = externalCandidate.value
  if (!candidate) return
  let applied = 0
  if (externalFieldSelection.name && candidate.name) {
    form.name = candidate.name
    applied += 1
  }
  if (externalFieldSelection.mpn && candidate.mpn) {
    form.mpn = candidate.mpn
    applied += 1
  }
  if (externalFieldSelection.package && candidate.package) {
    form.package = candidate.package
    applied += 1
  }
  if (externalFieldSelection.description && candidate.description) {
    form.description = candidate.description
    applied += 1
  }
  if (externalFieldSelection.manufacturer && matchingManufacturer.value) {
    form.manufacturer_id = matchingManufacturer.value.id
    applied += 1
  }
  for (const index of externalSelectedParams.value) {
    const mapping = externalMappings.value.find((item) => item.candidate_index === index)
    if (!mapping || !mapping.selectable || !mapping.definition_id) continue
    const definition = parameterDefs.value.find((item) => item.id === mapping.definition_id)
    if (!definition) continue
    const entry = paramEntry(definition.id)
    if (definition.data_type === 'boolean') {
      entry.value = mapping.converted_value === 'true' ? 'true' : 'false'
    } else {
      entry.value = mapping.converted_value ?? ''
    }
    if (definition.data_type === 'number') {
      entry.unit = mapping.unit ?? definition.base_unit ?? null
    }
    applied += 1
  }
  externalApplyMessage.value = applied
    ? `已填入 ${applied} 项。请核对分类、必填字段、单位与数值后提交；未勾选的内容不会写入。`
    : '没有可填入的字段，请检查勾选或先选择分类以映射参数。'
  if (
    externalFieldSelection.manufacturer &&
    candidate.manufacturer &&
    !matchingManufacturer.value
  ) {
    message.warning(
      `本地制造商目录中没有“${candidate.manufacturer}”，请先在目录中创建或手工选择制造商`,
    )
  }
}

function collectAppliedExternalFields(): string[] {
  const candidate = externalCandidate.value
  if (!candidate) return []
  const same = (left: string | null | undefined, right: string | null | undefined): boolean =>
    (left ?? '').trim() === (right ?? '').trim()
  const result: string[] = []
  if (candidate.name && same(form.name, candidate.name)) result.push('name')
  if (candidate.mpn && same(form.mpn, candidate.mpn)) result.push('mpn')
  if (candidate.package && same(form.package, candidate.package)) result.push('package')
  if (candidate.description && same(form.description, candidate.description)) {
    result.push('description')
  }
  if (
    candidate.manufacturer &&
    matchingManufacturer.value &&
    form.manufacturer_id === matchingManufacturer.value.id
  ) {
    result.push('manufacturer')
  }
  for (const mapping of externalMappings.value) {
    if (
      mapping.status !== 'ready' ||
      !mapping.definition_id ||
      !externalSelectedParams.value.includes(mapping.candidate_index)
    ) {
      continue
    }
    const definition = parameterDefs.value.find((item) => item.id === mapping.definition_id)
    if (!definition) continue
    const entry = paramValues.value[definition.id]
    if (!entry) continue
    if (definition.data_type === 'boolean') {
      if ((entry.value === 'true') === (mapping.converted_value === 'true')) {
        result.push(`parameters:${mapping.candidate_key}`)
      }
    } else if (definition.data_type === 'number') {
      if (
        same(entry.value, mapping.converted_value) &&
        (entry.unit ?? definition.base_unit) === (mapping.unit ?? definition.base_unit)
      ) {
        result.push(`parameters:${mapping.candidate_key}`)
      }
    } else if (same(entry.value, mapping.converted_value)) {
      result.push(`parameters:${mapping.candidate_key}`)
    }
  }
  return [...new Set(result)]
}

async function onAiApply(payload: {
  jobId: string
  result: AiPartCandidateResult
  fields: string[]
  parameterKeys: string[]
}): Promise<void> {
  const selected = new Set(payload.fields)
  const result = payload.result
  const fieldValues = new Map(result.fields.map((item) => [item.field, item.candidate_value]))
  const applied: string[] = []
  if (selected.has('category') && result.category_id) {
    if (form.category_id !== result.category_id) {
      form.category_id = result.category_id
      await loadParameterDefs(result.category_id)
    }
    applied.push('category')
  }
  if (selected.has('name') && fieldValues.get('name')) {
    form.name = String(fieldValues.get('name'))
    applied.push('name')
  }
  if (selected.has('mpn') && fieldValues.get('mpn')) {
    form.mpn = String(fieldValues.get('mpn'))
    applied.push('mpn')
  }
  if (selected.has('manufacturer') && result.manufacturer_id) {
    form.manufacturer_id = result.manufacturer_id
    applied.push('manufacturer')
  }
  if (selected.has('package') && fieldValues.get('package') !== null) {
    form.package = String(fieldValues.get('package') ?? '')
    applied.push('package')
  }
  if (selected.has('description') && fieldValues.get('description') !== null) {
    form.description = String(fieldValues.get('description') ?? '')
    applied.push('description')
  }
  if (selected.has('tags') && Array.isArray(fieldValues.get('tags'))) {
    form.tags = (fieldValues.get('tags') as unknown[]).map(String)
    applied.push('tags')
  }
  if (selected.has('base_unit') && fieldValues.get('base_unit')) {
    form.base_unit = String(fieldValues.get('base_unit'))
    applied.push('base_unit')
  }
  for (const key of payload.parameterKeys) {
    const candidate = result.parameters.find(
      (item) => item.key === key && item.matched && item.definition_id,
    )
    if (!candidate || candidate.value === null || candidate.value === undefined) continue
    const definition = parameterDefs.value.find((item) => item.id === candidate.definition_id)
    if (!definition) continue
    const entry = paramEntry(definition.id)
    if (definition.data_type === 'boolean') {
      entry.value = candidate.value === true || candidate.value === 'true' ? 'true' : 'false'
    } else {
      entry.value = String(candidate.value)
    }
    if (definition.data_type === 'number') {
      entry.unit = candidate.unit ?? definition.base_unit ?? null
    }
    applied.push(`parameters:${candidate.key}`)
  }
  aiSourceJobId.value = payload.jobId
  aiAppliedFields.value = [...new Set(applied)]
  message.success(
    applied.length
      ? `已填入 ${applied.length} 项 AI 候选；请核对后保存，提交时会记录 AI 来源。`
      : '没有可填入的候选项。',
  )
  if (
    selected.has('manufacturer') &&
    !result.manufacturer_id &&
    result.manufacturer_name
  ) {
    message.warning(
      `本地制造商目录中没有“${result.manufacturer_name}”，不会自动创建，请手工选择或先创建制造商。`,
    )
  }
  if (aiSourceJobId.value && result.duplicates.length) {
    message.warning('AI 候选发现可能的重复物料，请确认不会重复建档。')
  }
}

function goBack(): void {
  if (isEdit.value && partId.value) {
    void router.push({ name: 'part-detail', params: { id: partId.value } })
  } else {
    void router.push({ name: 'parts' })
  }
}

function initializeParamEntries(): void {
  const next: Record<string, ParameterEntry> = {}
  for (const def of parameterDefs.value) {
    next[def.id] = {
      value: '',
      unit: def.data_type === 'number' && def.unit_family ? (def.base_unit ?? null) : null,
    }
  }
  paramValues.value = next
}

async function loadParameterDefs(categoryId: string | null): Promise<void> {
  paramError.value = null
  parameterDefs.value = []
  initializeParamEntries()
  if (!categoryId) return
  paramLoading.value = true
  try {
    parameterDefs.value = await categoriesApi.parameters(categoryId)
    initializeParamEntries()
  } catch (err) {
    paramError.value = err
    parameterDefs.value = []
    initializeParamEntries()
  } finally {
    paramLoading.value = false
  }
}

function paramEntry(definitionId: string): ParameterEntry {
  const existing = paramValues.value[definitionId]
  if (existing) return existing
  const def = parameterDefs.value.find((item) => item.id === definitionId)
  const created: ParameterEntry = {
    value: '',
    unit: def?.data_type === 'number' && def.unit_family ? (def.base_unit ?? null) : null,
  }
  paramValues.value[definitionId] = created
  return created
}

function unitOptionsFor(def: ParameterDefinitionView): { label: string; value: string }[] {
  const family = meta.unitFamilies.find((item) => item.name === def.unit_family)
  const units = family?.units ?? (def.base_unit ? [def.base_unit] : [])
  return units.map((unit) => ({ label: unit, value: unit }))
}

function booleanOptions(def: ParameterDefinitionView): { label: string; value: string }[] {
  const options = [
    { label: '是', value: 'true' },
    { label: '否', value: 'false' },
  ]
  return def.required ? options : [{ label: '未设置', value: 'unset' }, ...options]
}

function parameterHint(def: ParameterDefinitionView): string {
  const hints: string[] = []
  if (def.description) hints.push(def.description)
  if (def.data_type === 'number') {
    if (def.scale !== null) hints.push(`小数位 ${def.scale}`)
    if (def.min_value !== null || def.max_value !== null) {
      hints.push(`范围 ${def.min_value ?? '—'} ~ ${def.max_value ?? '—'}`)
    }
    if (def.unit_family && def.base_unit) hints.push(`基础单位 ${def.base_unit}`)
  }
  if (def.inherited) hints.push(`继承自 ${def.source_category_name}`)
  return hints.join(' · ')
}

function applyParameterValues(data: PartDetail): void {
  const next: Record<string, ParameterEntry> = {}
  for (const def of parameterDefs.value) {
    const entry: ParameterEntry = {
      value: '',
      unit: def.data_type === 'number' && def.unit_family ? (def.base_unit ?? null) : null,
    }
    const existing = data.parameters.find((item) => item.definition_id === def.id)
    if (existing) {
      if (def.data_type === 'boolean') {
        entry.value = existing.value === true ? 'true' : existing.value === false ? 'false' : 'unset'
      } else if (existing.value !== null && existing.value !== undefined) {
        entry.value = String(existing.value)
      }
      if (def.data_type === 'number' && def.unit_family && existing.value_unit) {
        entry.unit = existing.value_unit
      }
    }
    next[def.id] = entry
  }
  paramValues.value = next
}

function applyPart(data: PartDetail): void {
  original.value = data
  revision.value = data.revision
  form.internal_code = data.internal_code
  form.name = data.name
  form.category_id = data.category_id
  form.manufacturer_id = data.manufacturer_id
  form.mpn = data.mpn ?? ''
  form.package = data.package ?? ''
  form.description = data.description ?? ''
  form.base_unit = data.base_unit
  form.quantity_scale = data.quantity_scale
  form.min_stock = data.min_stock ?? ''
  form.tags = [...data.tags]
  form.status = data.status === 'inactive' ? 'inactive' : 'active'
}

async function loadPart(): Promise<void> {
  loading.value = true
  loadError.value = null
  saveError.value = null
  try {
    const data = await partsApi.get(partId.value)
    applyPart(data)
    await loadParameterDefs(data.category_id)
    applyParameterValues(data)
    duplicateCandidates.value = data.duplicate_candidates
    duplicateError.value = null
  } catch (err) {
    loadError.value = err
    original.value = null
  } finally {
    loading.value = false
  }
}

async function reloadLatest(): Promise<void> {
  message.warning('已重新加载最新数据，未保存的修改已丢弃')
  duplicateCandidates.value = []
  await loadPart()
}

async function loadManufacturers(): Promise<void> {
  try {
    const result = await directoryApi.listManufacturers({ page: 1, page_size: 100, sort: 'name' })
    manufacturers.value = result.items
  } catch {
    manufacturers.value = []
  }
}

async function checkDuplicates(): Promise<void> {
  const mpn = form.mpn.trim()
  if (!mpn) {
    duplicateCandidates.value = []
    duplicateError.value = null
    return
  }
  duplicateLoading.value = true
  duplicateError.value = null
  try {
    duplicateCandidates.value = await partsApi.duplicateCandidates({
      manufacturer_id: form.manufacturer_id ?? undefined,
      mpn,
      exclude_part_id: isEdit.value ? partId.value : undefined,
    })
  } catch (err) {
    duplicateError.value = err
    duplicateCandidates.value = []
  } finally {
    duplicateLoading.value = false
  }
}

let duplicateTimer: ReturnType<typeof setTimeout> | undefined
watch(
  () => [form.manufacturer_id, form.mpn] as const,
  () => {
    if (duplicateTimer) clearTimeout(duplicateTimer)
    if (!form.mpn.trim()) {
      duplicateCandidates.value = []
      duplicateError.value = null
      return
    }
    duplicateTimer = setTimeout(() => void checkDuplicates(), 500)
  },
)

async function onCategoryChange(value: string | null): Promise<void> {
  if (value === form.category_id) return
  form.category_id = value
  saveError.value = null
  await loadParameterDefs(value)
  if (externalCandidate.value) await refreshExternalMappings(true)
}

function buildParameters(): ParameterValueInput[] | null {
  const missing: string[] = []
  const result: ParameterValueInput[] = []
  for (const def of parameterDefs.value) {
    const entry = paramEntry(def.id)
    const raw = entry.value.trim()
    if (def.data_type === 'number') {
      if (!raw) {
        if (def.required) missing.push(def.label)
        continue
      }
      result.push({
        definition_id: def.id,
        value: raw,
        unit: def.unit_family ? (entry.unit || def.base_unit || null) : null,
      })
    } else if (def.data_type === 'boolean') {
      if (raw !== 'true' && raw !== 'false') {
        if (def.required) missing.push(def.label)
        continue
      }
      result.push({ definition_id: def.id, value: raw === 'true' })
    } else {
      if (!raw) {
        if (def.required) missing.push(def.label)
        continue
      }
      result.push({ definition_id: def.id, value: raw })
    }
  }
  if (missing.length) {
    message.warning(`请填写必填参数：${missing.join('、')}`)
    return null
  }
  return result
}

async function save(): Promise<void> {
  saveError.value = null
  if (isArchived.value) {
    message.warning('已归档物料需先恢复后才能编辑')
    return
  }
  if (!form.name.trim()) {
    message.warning('请填写物料名称')
    return
  }
  if (!form.category_id) {
    message.warning('请选择分类')
    return
  }
  if (!form.base_unit.trim()) {
    message.warning('请填写计量单位')
    return
  }
  const parameters = buildParameters()
  if (parameters === null) return

  const tags = [...new Set(form.tags.map((tag) => tag.trim()).filter(Boolean))]
  const aiSource =
    aiSourceJobId.value && aiAppliedFields.value.length
      ? { job_id: aiSourceJobId.value, applied_fields: [...aiAppliedFields.value] }
      : null
  const common = {
    name: form.name.trim(),
    category_id: form.category_id,
    manufacturer_id: form.manufacturer_id ?? null,
    mpn: form.mpn.trim() || null,
    package: form.package.trim() || null,
    description: form.description.trim() || null,
    base_unit: form.base_unit.trim(),
    quantity_scale: form.quantity_scale,
    min_stock: form.min_stock.trim() || null,
    tags,
    parameters,
    status: form.status,
  }

  saving.value = true
  try {
    let saved: PartDetail
    if (isEdit.value) {
      const payload: PartUpdate = {
        revision: revision.value,
        ...common,
        ...(aiSource ? { ai_source: aiSource } : {}),
      }
      saved = await partsApi.update(partId.value, payload)
      message.success('物料已保存')
    } else {
      const payload: PartCreate = {
        ...common,
        internal_code: form.internal_code.trim() || null,
        ...(aiSource ? { ai_source: aiSource } : {}),
      }
      const appliedFields = collectAppliedExternalFields()
      if (
        !aiSource &&
        externalCandidate.value?.snapshot_id &&
        appliedFields.length > 0
      ) {
        const created = await externalApi.createPart({
          snapshot_id: externalCandidate.value.snapshot_id,
          part: payload,
          applied_fields: appliedFields,
        })
        saved = created.part
      } else {
        saved = await partsApi.create(payload)
      }
      message.success('物料已创建')
    }
    await router.replace({ name: 'part-detail', params: { id: saved.id } })
  } catch (err) {
    saveError.value = err
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  void meta.ensureLoaded()
  void loadManufacturers()
  if (isEdit.value) {
    await loadPart()
  } else {
    const query = route.query
    if (typeof query.name === 'string' && query.name) form.name = query.name
    if (typeof query.mpn === 'string' && query.mpn) form.mpn = query.mpn
    if (typeof query.description === 'string' && query.description) {
      form.description = query.description
    }
    if (typeof query.package === 'string' && query.package) form.package = query.package
  }
})
</script>

<template>
  <div>
    <PageHeader
      :title="isEdit ? '编辑物料' : '新建物料'"
      :subtitle="
        isEdit
          ? '保存时会携带 revision，避免覆盖其他用户的并发修改。'
          : '内部编号留空时由系统自动生成；分类决定可填写的动态参数。'
      "
    >
      <template #extra>
        <NButton @click="goBack">返回</NButton>
      </template>
    </PageHeader>

    <ErrorAlert :error="loadError" title="物料加载失败" />
    <div v-if="loadError" style="margin-top: 10px">
      <NButton size="small" @click="loadPart">重试</NButton>
    </div>

    <div v-if="isEdit && loading && !original" class="ps-card ps-empty">
      <NSpin size="small" /> 加载中…
    </div>

    <div v-if="!isEdit || original" class="ps-stack">
      <ErrorAlert :error="saveError" title="保存失败" />
      <div v-if="isRevisionConflict" class="ps-actions">
        <NButton size="small" @click="reloadLatest">重新加载最新数据</NButton>
        <span class="ps-muted">重新加载会丢弃当前未保存的修改。</span>
      </div>
      <NAlert v-if="isArchived" type="warning" :bordered="false">
        该物料已归档，需先恢复后才能编辑。
      </NAlert>

      <AiPartCandidatePanel
        :part-id="isEdit ? partId : null"
        :category-id="form.category_id"
        :initial-mpn="form.mpn"
        :initial-supplier-sku="initialSupplierSku"
        :initial-description="form.description"
        @apply="onAiApply"
      />

      <div v-if="!isEdit" class="ps-card">
        <div class="ps-section-title">
          <span>从外部物料导入（可选）</span>
          <NButton size="small" type="primary" @click="openExternalSearch">
            查询外部候选
          </NButton>
        </div>
        <div v-if="!externalCandidate" class="ps-muted">
          可按 MPN、供应商 SKU 或关键词查询外部候选。查询失败或 Provider 不可用时仍可手工建档；
          外部信息必须经你逐字段确认后填入表单，不会自动覆盖或自动创建参数模板。
        </div>
        <div v-else class="ps-stack" style="gap: 12px">
          <div class="ps-hint-box">
            <div class="ps-row" style="justify-content: space-between">
              <strong>
                {{ externalCandidate.mpn ?? externalCandidate.external_id }}
                <span class="ps-muted">{{ externalCandidate.manufacturer ?? '未知制造商' }}</span>
              </strong>
              <NButton size="small" @click="clearExternalCandidate">移除候选</NButton>
            </div>
            <div class="ps-muted">
              来源 {{ externalCandidate.provider }} · {{ externalCandidate.source ?? 'Provider 数据' }}
              · 外部 ID <span class="ps-mono">{{ externalCandidate.external_id }}</span>
              · 查询时间 {{ formatDateTime(externalCandidate.queried_at) }}
            </div>
            <div v-if="externalCandidate.name" style="margin-top: 4px">
              {{ externalCandidate.name }}
            </div>
            <div v-if="externalCandidate.datasheet_url || externalCandidate.product_url" class="ps-row" style="justify-content: flex-start; gap: 12px; margin-top: 4px">
              <a
                v-if="safeExternalUrl(externalCandidate.datasheet_url)"
                class="ps-link"
                :href="safeExternalUrl(externalCandidate.datasheet_url) ?? undefined"
                target="_blank"
                rel="noopener noreferrer"
              >
                Datasheet
              </a>
              <a
                v-if="safeExternalUrl(externalCandidate.product_url)"
                class="ps-link"
                :href="safeExternalUrl(externalCandidate.product_url) ?? undefined"
                target="_blank"
                rel="noopener noreferrer"
              >
                产品页面
              </a>
              <span class="ps-muted">资料链接可在物料创建后于详情页确认关联为外部链接附件。</span>
            </div>
          </div>

          <div>
            <div class="ps-field-label">选择要导入的字段</div>
            <div class="ps-scope-grid">
              <label class="ps-scope-option">
                <input
                  v-model="externalFieldSelection.name"
                  class="ps-checkbox"
                  type="checkbox"
                  :disabled="!externalCandidate.name"
                >
                <span>
                  <strong>名称</strong>
                  <span class="ps-muted"> · {{ externalCandidate.name ?? '外部未提供' }}</span>
                </span>
              </label>
              <label class="ps-scope-option">
                <input
                  v-model="externalFieldSelection.mpn"
                  class="ps-checkbox"
                  type="checkbox"
                  :disabled="!externalCandidate.mpn"
                >
                <span>
                  <strong>MPN</strong>
                  <span class="ps-muted ps-mono"> · {{ externalCandidate.mpn ?? '外部未提供' }}</span>
                </span>
              </label>
              <label class="ps-scope-option">
                <input
                  v-model="externalFieldSelection.manufacturer"
                  class="ps-checkbox"
                  type="checkbox"
                  :disabled="!externalCandidate.manufacturer || !matchingManufacturer"
                >
                <span>
                  <strong>制造商</strong>
                  <span class="ps-muted">
                    · {{ externalCandidate.manufacturer ?? '外部未提供' }}
                    <template v-if="externalCandidate.manufacturer">
                      （{{ matchingManufacturer ? `本地匹配：${matchingManufacturer.name}` : '本地目录无匹配，需先创建' }}）
                    </template>
                  </span>
                </span>
              </label>
              <label class="ps-scope-option">
                <input
                  v-model="externalFieldSelection.package"
                  class="ps-checkbox"
                  type="checkbox"
                  :disabled="!externalCandidate.package"
                >
                <span>
                  <strong>封装</strong>
                  <span class="ps-muted"> · {{ externalCandidate.package ?? '外部未提供' }}</span>
                </span>
              </label>
              <label class="ps-scope-option">
                <input
                  v-model="externalFieldSelection.description"
                  class="ps-checkbox"
                  type="checkbox"
                  :disabled="!externalCandidate.description"
                >
                <span>
                  <strong>描述</strong>
                  <span class="ps-muted"> · {{ externalCandidate.description ?? '外部未提供' }}</span>
                </span>
              </label>
            </div>
          </div>

          <div>
            <div class="ps-field-label">技术参数映射（只映射到当前分类已有的参数模板）</div>
            <div v-if="!form.category_id" class="ps-muted">
              请先选择分类，系统会按该分类及上级分类的参数模板显示可映射项。
            </div>
            <div v-else-if="externalMappingLoading" class="ps-muted">正在映射参数…</div>
            <ErrorAlert v-else :error="externalMappingError" title="参数映射失败" />
            <template v-if="form.category_id && !externalMappingLoading && !externalMappingError">
              <div v-if="!externalMappings.length" class="ps-muted">
                外部候选没有可映射的技术参数。
              </div>
              <div v-else class="ps-table-wrap" style="margin-top: 6px">
                <table class="ps-table">
                  <thead>
                    <tr>
                      <th>选择</th>
                      <th>外部参数</th>
                      <th>外部原值</th>
                      <th>本地参数</th>
                      <th>映射结果</th>
                      <th>状态</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="mapping in externalMappings" :key="mapping.candidate_index">
                      <td>
                        <input
                          class="ps-checkbox"
                          type="checkbox"
                          :aria-label="`选择参数 ${mapping.candidate_label}`"
                          :checked="externalSelectedParams.includes(mapping.candidate_index)"
                          :disabled="!mapping.selectable"
                          @change="toggleExternalParam(mapping.candidate_index, mapping.selectable)"
                        >
                      </td>
                      <td>
                        <div>{{ mapping.candidate_label }}</div>
                        <div class="ps-muted ps-mono">{{ mapping.candidate_key }}</div>
                      </td>
                      <td class="ps-wrap">{{ mapping.raw_value }}</td>
                      <td>
                        <div>{{ mapping.definition_label ?? '—' }}</div>
                        <div class="ps-muted ps-mono">{{ mapping.definition_key ?? '无匹配定义' }}</div>
                      </td>
                      <td>
                        <span v-if="mapping.converted_value !== null">
                          {{ mapping.converted_value }} {{ mapping.unit ?? '' }}
                        </span>
                        <span v-else class="ps-muted">—</span>
                      </td>
                      <td class="ps-wrap">
                        <NTag
                          size="small"
                          :type="mapping.status === 'ready' ? 'success' : mapping.status === 'unit_incompatible' || mapping.status === 'type_mismatch' ? 'error' : 'warning'"
                          :bordered="false"
                        >
                          {{ externalMappingStatusLabels[mapping.status] ?? mapping.status }}
                        </NTag>
                        <div v-if="mapping.reason" class="ps-muted">{{ mapping.reason }}</div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
          </div>

          <div class="ps-actions">
            <NButton type="primary" :disabled="externalMappingLoading" @click="applyExternalCandidate">
              将所选字段和参数填入表单
            </NButton>
            <span class="ps-muted">
              已选 {{ selectedExternalFieldCount }} 个字段与 {{ externalSelectedParams.length }} 个参数；
              提交时会记录外部来源。
            </span>
          </div>
          <NAlert v-if="externalApplyMessage" type="success" :bordered="false">
            {{ externalApplyMessage }}
          </NAlert>
        </div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>基本信息</span>
          <span v-if="isEdit && original" class="ps-muted">
            当前 revision：{{ revision }} · 状态：<StatusTag kind="part" :value="original.status" />
          </span>
        </div>
        <div class="ps-form-grid">
          <div v-if="!isEdit" class="ps-field">
            <label class="ps-field-label" for="part-internal-code">内部编号（留空自动生成）</label>
            <NInput
              :input-props="{ id: 'part-internal-code' }"
              v-model:value="form.internal_code"
              placeholder="例如 IC-0001"
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label" for="part-name">名称（必填）</label>
            <NInput :input-props="{ id: 'part-name' }" v-model:value="form.name" placeholder="物料名称" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">分类（必填）</label>
            <CategoryTreeSelect
              :model-value="form.category_id"
              placeholder="选择分类"
              :clearable="false"
              @update:model-value="onCategoryChange"
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">制造商</label>
            <NSelect
              v-model:value="form.manufacturer_id"
              :options="manufacturerOptions"
              placeholder="无制造商 / 自制件可不填"
              filterable
              clearable
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label" for="part-mpn">制造商型号（MPN）</label>
            <NInput :input-props="{ id: 'part-mpn' }" v-model:value="form.mpn" placeholder="没有型号可留空" />
            <span class="ps-muted">填写后会自动按“制造商 + 型号”查重提示</span>
          </div>
          <div class="ps-field">
            <label class="ps-field-label" for="part-package">封装</label>
            <NInput :input-props="{ id: 'part-package' }" v-model:value="form.package" placeholder="例如 0603、TO-247" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label" for="part-unit">计量单位（必填）</label>
            <NAutoComplete
              :input-props="{ id: 'part-unit' }"
              v-model:value="form.base_unit"
              :options="baseUnitOptions"
              placeholder="例如 pcs、m、g"
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">数量小数位</label>
            <NSelect v-model:value="form.quantity_scale" :options="quantityScaleOptions" />
            <span class="ps-muted">整件单位（如 pcs）须为 0 位小数；有库存后基础单位与小数位不可修改</span>
          </div>
          <div class="ps-field">
            <label class="ps-field-label" for="part-min-stock">最低库存（十进制字符串，可空）</label>
            <NInput
              :input-props="{ id: 'part-min-stock' }"
              v-model:value="form.min_stock"
              :placeholder="`单位：${form.base_unit || '计量单位'}`"
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">档案状态</label>
            <NSelect v-model:value="form.status" :options="statusOptions" />
          </div>
          <div class="ps-field ps-span-2">
            <label class="ps-field-label">标签</label>
            <NDynamicTags v-model:value="form.tags" />
          </div>
          <div class="ps-field ps-span-2">
            <label class="ps-field-label" for="part-description">描述</label>
            <NInput
              :input-props="{ id: 'part-description' }"
              v-model:value="form.description"
              type="textarea"
              :autosize="{ minRows: 3, maxRows: 8 }"
              placeholder="用途、备注等"
            />
          </div>
        </div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>分类参数</span>
          <span class="ps-muted">按所选分类及上级分类的参数模板填写，服务端校验类型与单位</span>
        </div>
        <ErrorAlert :error="paramError" title="参数模板加载失败" />
        <div v-if="!form.category_id" class="ps-empty">请先选择分类以加载参数模板</div>
        <div v-else-if="paramLoading" class="ps-empty">参数模板加载中…</div>
        <div v-else-if="!parameterDefs.length" class="ps-empty">该分类及其上级分类未定义参数模板</div>
        <div v-else class="ps-form-grid">
          <div v-for="def in parameterDefs" :key="def.id" class="ps-field">
            <span class="ps-field-label">
              {{ def.label }}
              <span v-if="def.required" style="color: var(--ps-danger)">*</span>
              <span class="ps-muted"> · {{ def.key }}</span>
            </span>
            <template v-if="def.data_type === 'text'">
              <NInput v-model:value="paramEntry(def.id).value" placeholder="文本" />
            </template>
            <template v-else-if="def.data_type === 'number'">
              <div class="ps-row" style="flex-wrap: nowrap; gap: 6px">
                <NInput
                  v-model:value="paramEntry(def.id).value"
                  placeholder="十进制数值"
                />
                <NSelect
                  v-if="def.unit_family"
                  v-model:value="paramEntry(def.id).unit"
                  :options="unitOptionsFor(def)"
                  style="width: 104px; flex: none"
                />
                <span v-else class="ps-muted">无单位</span>
              </div>
            </template>
            <template v-else-if="def.data_type === 'boolean'">
              <NSelect
                v-model:value="paramEntry(def.id).value"
                :options="booleanOptions(def)"
              />
            </template>
            <template v-else>
              <NSelect
                v-model:value="paramEntry(def.id).value"
                :options="def.options.map((option) => ({ label: option, value: option }))"
                placeholder="选择枚举值"
              />
            </template>
            <span v-if="parameterHint(def)" class="ps-muted">{{ parameterHint(def) }}</span>
          </div>
        </div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>重复候选检查</span>
          <span class="ps-muted">系统不会自动合并，由你确认是否复用已有物料</span>
        </div>
        <div v-if="!form.mpn.trim()" class="ps-muted">填写制造商型号（MPN）后自动查重。</div>
        <div v-else-if="duplicateLoading" class="ps-muted">正在查重…</div>
        <ErrorAlert :error="duplicateError" title="查重失败" />
        <template v-if="!duplicateLoading && !duplicateError">
          <div v-if="duplicateCandidates.length">
            <NAlert
              type="warning"
              :bordered="false"
              title="发现同制造商同型号的候选物料"
              style="margin-bottom: 8px"
            >
              请确认是复用已有物料还是继续新建；系统不会自动合并。
            </NAlert>
            <div class="ps-table-wrap">
              <table class="ps-table">
                <thead>
                  <tr>
                    <th>内部编号</th>
                    <th>名称</th>
                    <th>制造商</th>
                    <th>型号</th>
                    <th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="candidate in duplicateCandidates" :key="candidate.id">
                    <td>
                      <RouterLink
                        class="ps-link ps-mono"
                        :to="{ name: 'part-detail', params: { id: candidate.id } }"
                        target="_blank"
                      >
                        {{ candidate.internal_code }}
                      </RouterLink>
                    </td>
                    <td>{{ candidate.name }}</td>
                    <td>{{ candidate.manufacturer_name ?? '—' }}</td>
                    <td class="ps-mono">{{ candidate.mpn ?? '—' }}</td>
                    <td><StatusTag kind="part" :value="candidate.status" /></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
          <div v-else class="ps-muted">未发现同制造商同型号的候选物料。</div>
        </template>
      </div>

      <div class="ps-card ps-actions">
        <NButton
          type="primary"
          :loading="saving"
          :disabled="isArchived"
          @click="save"
        >
          {{ isEdit ? '保存修改' : '创建物料' }}
        </NButton>
        <NButton @click="goBack">取消</NButton>
      </div>
    </div>

    <NModal
      v-model:show="externalSearchOpen"
      preset="card"
      title="查询外部物料候选"
      :style="{ width: 'min(1080px, calc(100vw - 24px))' }"
    >
      <ExternalCandidateSearch
        action-label="填入表单"
        @select="onExternalCandidateSelected"
      />
    </NModal>
  </div>
</template>
