<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NAlert,
  NButton,
  NInput,
  NInputNumber,
  NModal,
  NSelect,
  NSwitch,
  useDialog,
  useMessage,
} from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import {
  bomVersionsApi,
  bomsApi,
  exportUrl,
  projectsApi,
} from '@/api/endpoints'
import type {
  BomChildVersionRef,
  BomItemView,
  BomType,
  BomVersionDetail,
  BomView,
  ProjectDetail,
  ProjectOwnerOptionView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import PartSelect from '@/components/PartSelect.vue'
import StatusTag from '@/components/StatusTag.vue'
import BomBatchEditModal from '@/components/project/BomBatchEditModal.vue'
import BomDiffModal from '@/components/project/BomDiffModal.vue'
import BomShortagePanel from '@/components/project/BomShortagePanel.vue'
import BomTreePanel from '@/components/project/BomTreePanel.vue'
import BomUpgradePanel from '@/components/project/BomUpgradePanel.vue'
import BomValidationPanel from '@/components/project/BomValidationPanel.vue'
import BomWhereUsedPanel from '@/components/project/BomWhereUsedPanel.vue'
import { useAuthStore } from '@/stores/auth'
import {
  bomTypeLabel,
  bomVersionStateLabel,
  formatDateTime,
  formatQuantity,
  parameterTypeLabel,
} from '@/utils/format'
import { isPositiveDecimal } from '@/utils/workflow'

const route = useRoute()
const router = useRouter()
const dialog = useDialog()
const message = useMessage()
const auth = useAuthStore()

const canWrite = computed(() => auth.hasPermission('bom.write'))
const canPurchase = computed(() => auth.hasPermission('purchase.write'))
const canEditPart = computed(() => auth.hasPermission('material.edit'))

const bomId = computed(() => String(route.params.id ?? ''))
const bom = ref<BomView | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)
const actionError = ref<unknown>(null)

const selectedVersionId = ref<string | null>(null)
const version = ref<BomVersionDetail | null>(null)
const versionLoading = ref(false)
const versionError = ref<unknown>(null)

const project = ref<ProjectDetail | null>(null)
const projectError = ref<unknown>(null)

const projectArchived = computed(() => project.value?.status === 'archived')
const projectReady = computed(
  () =>
    project.value !== null &&
    project.value.id === bom.value?.project_id &&
    project.value.status === 'active',
)
const editingAllowed = computed(
  () => canWrite.value && version.value?.state === 'draft' && projectReady.value,
)
const versionActionAllowed = computed(() => canWrite.value && projectReady.value)

const versionOptions = computed(() =>
  (bom.value?.versions ?? []).map((summary) => ({
    label: `${summary.version}（${bomVersionStateLabel(summary.state)} · ${summary.item_count} 项）`,
    value: summary.id,
  })),
)

const copyOptions = computed(() =>
  (bom.value?.versions ?? []).map((summary) => ({
    label: `${summary.version}（${bomVersionStateLabel(summary.state)}）`,
    value: summary.id,
  })),
)

const bomCsvHref = computed(() => bomExportUrl('csv'))
const bomXlsxHref = computed(() => bomExportUrl('xlsx'))
const bomExplodedCsvHref = computed(() => bomHierarchyExportUrl('csv'))
const bomExplodedXlsxHref = computed(() => bomHierarchyExportUrl('xlsx'))
const bomLeafCsvHref = computed(() => bomUsageExportUrl('bom-exploded', 'csv'))
const bomLeafXlsxHref = computed(() => bomUsageExportUrl('bom-exploded', 'xlsx'))
const bomAggregateCsvHref = computed(() => bomUsageExportUrl('bom-aggregate', 'csv'))
const bomAggregateXlsxHref = computed(() => bomUsageExportUrl('bom-aggregate', 'xlsx'))

const diffOpen = ref(false)
const batchOpen = ref(false)
const exportPlannedQuantity = ref<number | null>(1)

function bomExportUrl(format: 'csv' | 'xlsx'): string {
  return exportUrl('bom', { bom_version_id: selectedVersionId.value ?? undefined, format })
}

function bomHierarchyExportUrl(format: 'csv' | 'xlsx'): string {
  return exportUrl('bom-hierarchy', {
    bom_version_id: selectedVersionId.value ?? undefined,
    format,
  })
}

function bomUsageExportUrl(
  resource: 'bom-exploded' | 'bom-aggregate',
  format: 'csv' | 'xlsx',
): string {
  return exportUrl(resource, {
    bom_version_id: selectedVersionId.value ?? undefined,
    planned_quantity: exportPlannedQuantity.value ?? undefined,
    format,
  })
}

function pickDefaultVersion(): string | null {
  const versions = [...(bom.value?.versions ?? [])]
  if (!versions.length) return null
  versions.sort((a, b) => a.created_at.localeCompare(b.created_at))
  return versions[versions.length - 1]?.id ?? null
}

async function loadVersion(versionId: string): Promise<void> {
  versionLoading.value = true
  versionError.value = null
  try {
    const detail = await bomVersionsApi.get(versionId)
    version.value = detail
    const summary = bom.value?.versions.find((row) => row.id === detail.id)
    if (summary) summary.item_count = detail.items.length
    await loadProject(detail.project_id)
  } catch (err) {
    versionError.value = err
    version.value = null
  } finally {
    versionLoading.value = false
  }
}

async function loadProject(projectId: string): Promise<void> {
  if (project.value?.id === projectId) return
  try {
    project.value = await projectsApi.get(projectId)
    projectError.value = null
  } catch (err) {
    project.value = null
    projectError.value = err
  }
}

async function loadBom(): Promise<void> {
  loading.value = true
  error.value = null
  actionError.value = null
  try {
    const detail = await bomsApi.get(bomId.value)
    bom.value = detail
    await loadProject(detail.project_id)
    const requested = typeof route.query.version === 'string' ? route.query.version : null
    const valid = requested && detail.versions.some((row) => row.id === requested) ? requested : null
    const nextVersion = valid ?? pickDefaultVersion()
    selectedVersionId.value = nextVersion
    if (nextVersion) {
      if (valid !== nextVersion) {
        await router.replace({
          name: 'bom-detail',
          params: { id: detail.id },
          query: { ...route.query, version: nextVersion },
        })
      }
      await loadVersion(nextVersion)
    } else {
      version.value = null
    }
  } catch (err) {
    error.value = err
    bom.value = null
    version.value = null
  } finally {
    loading.value = false
  }
}

async function refreshBomSummary(): Promise<void> {
  try {
    bom.value = await bomsApi.get(bomId.value)
  } catch {
    // The visible details remain authoritative for the current page.
  }
}

async function selectVersion(value: string | null): Promise<void> {
  if (!value || value === selectedVersionId.value) return
  await router.replace({
    name: 'bom-detail',
    params: { id: bomId.value },
    query: { ...route.query, version: value },
  })
}

// ------------------------------------------------------------------ BOM edit
const bomModalOpen = ref(false)
const bomError = ref<unknown>(null)
const savingBom = ref(false)
const bomForm = reactive<{
  code: string
  name: string
  description: string
  bom_type: BomType
  design_revision: string
  pcb_revision: string
  git_url: string
  eda_url: string
  doc_url: string
  maintainer_id: string | null
}>({
  code: '',
  name: '',
  description: '',
  bom_type: 'generic',
  design_revision: '',
  pcb_revision: '',
  git_url: '',
  eda_url: '',
  doc_url: '',
  maintainer_id: null,
})
const maintainerOptions = ref<ProjectOwnerOptionView[]>([])
const maintainerLoading = ref(false)
const maintainerSelectOptions = computed(() =>
  maintainerOptions.value.map((user) => ({
    label: `${user.display_name}（${user.username}）`,
    value: user.id,
  })),
)
const bomTypeOptions: { label: string; value: BomType }[] = [
  { label: 'PCB', value: 'pcb' },
  { label: '单板', value: 'board' },
  { label: '模块', value: 'module' },
  { label: '整机', value: 'system' },
  { label: '通用', value: 'generic' },
]

async function loadMaintainerOptions(): Promise<void> {
  maintainerLoading.value = true
  try {
    maintainerOptions.value = await projectsApi.ownerOptions()
  } catch {
    maintainerOptions.value = []
  } finally {
    maintainerLoading.value = false
  }
}

function openBomEdit(): void {
  if (!bom.value) return
  bomForm.code = bom.value.code
  bomForm.name = bom.value.name
  bomForm.description = bom.value.description ?? ''
  bomForm.bom_type = bom.value.bom_type
  bomForm.design_revision = bom.value.design_revision ?? ''
  bomForm.pcb_revision = bom.value.pcb_revision ?? ''
  bomForm.git_url = bom.value.git_url ?? ''
  bomForm.eda_url = bom.value.eda_url ?? ''
  bomForm.doc_url = bom.value.doc_url ?? ''
  bomForm.maintainer_id = bom.value.maintainer_id
  bomError.value = null
  bomModalOpen.value = true
  void loadMaintainerOptions()
}

async function saveBom(): Promise<void> {
  if (!bom.value) return
  bomError.value = null
  if (!bomForm.code.trim() || !bomForm.name.trim()) {
    message.warning('请填写 BOM 编号与名称')
    return
  }
  savingBom.value = true
  try {
    await bomsApi.update(bom.value.id, {
      code: bomForm.code.trim(),
      name: bomForm.name.trim(),
      description: bomForm.description.trim() || null,
      bom_type: bomForm.bom_type,
      design_revision: bomForm.design_revision.trim() || null,
      pcb_revision: bomForm.pcb_revision.trim() || null,
      git_url: bomForm.git_url.trim() || null,
      eda_url: bomForm.eda_url.trim() || null,
      doc_url: bomForm.doc_url.trim() || null,
      maintainer_id: bomForm.maintainer_id,
    })
    message.success('BOM 信息已更新')
    bomModalOpen.value = false
    await refreshBomSummary()
  } catch (err) {
    bomError.value = err
  } finally {
    savingBom.value = false
  }
}

function toggleBomArchive(): void {
  const current = bom.value
  if (!current || !canWrite.value) return
  const archiving = current.status !== 'archived'
  dialog.warning({
    title: archiving ? '归档 BOM' : '恢复 BOM',
    content: archiving
      ? '归档 BOM 后不能新建版本、编辑明细或发布，已发布版本仍可查看、分析缺料和导出。确定归档吗？'
      : '恢复 BOM 后可重新创建版本和编辑草稿。确定恢复吗？',
    positiveText: archiving ? '归档' : '恢复',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        bom.value = archiving
          ? await bomsApi.archive(current.id)
          : await bomsApi.unarchive(current.id)
        message.success(archiving ? 'BOM 已归档' : 'BOM 已恢复')
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

// ------------------------------------------------------------------ version create
const versionModalOpen = ref(false)
const versionModalError = ref<unknown>(null)
const creatingVersion = ref(false)
const versionForm = reactive<{
  version: string
  copy_from_version_id: string | null
  previous_version_id: string | null
  note: string
  design_revision: string
  doc_url: string
}>({
  version: '',
  copy_from_version_id: null,
  previous_version_id: null,
  note: '',
  design_revision: '',
  doc_url: '',
})

function openVersionModal(): void {
  versionForm.version = ''
  versionForm.copy_from_version_id = selectedVersionId.value
  versionForm.previous_version_id = selectedVersionId.value
  versionForm.note = ''
  versionForm.design_revision = ''
  versionForm.doc_url = ''
  versionModalError.value = null
  versionModalOpen.value = true
}

async function createVersion(): Promise<void> {
  if (!bom.value) return
  versionModalError.value = null
  if (!versionForm.version.trim()) {
    message.warning('请填写版本号')
    return
  }
  creatingVersion.value = true
  try {
    const created = await bomsApi.createVersion(bom.value.id, {
      version: versionForm.version.trim(),
      copy_from_version_id: versionForm.copy_from_version_id,
      previous_version_id: versionForm.previous_version_id,
      note: versionForm.note.trim() || null,
      design_revision: versionForm.design_revision.trim() || null,
      doc_url: versionForm.doc_url.trim() || null,
    })
    message.success('BOM 版本已创建')
    versionModalOpen.value = false
    await refreshBomSummary()
    selectedVersionId.value = created.id
    await router.replace({
      name: 'bom-detail',
      params: { id: bomId.value },
      query: { ...route.query, version: created.id },
    })
    await loadVersion(created.id)
  } catch (err) {
    versionModalError.value = err
  } finally {
    creatingVersion.value = false
  }
}

// ------------------------------------------------------------------ release / archive
function confirmRelease(): void {
  const current = version.value
  if (!current) return
  dialog.warning({
    title: '发布 BOM 版本',
    content: `发布版本 ${current.version} 后会为每条已匹配明细生成物料身份与参数快照，版本将变为只读，不能继续增删改明细。确定发布吗？`,
    positiveText: '发布',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        version.value = await bomVersionsApi.release(current.id)
        message.success('BOM 版本已发布')
        await refreshBomSummary()
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

function confirmArchiveVersion(): void {
  const current = version.value
  if (!current) return
  dialog.warning({
    title: '归档 BOM 版本',
    content: `归档版本 ${current.version} 后将只读保留，可继续查看明细与快照，但不能恢复或修改。确定归档吗？`,
    positiveText: '归档',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        version.value = await bomVersionsApi.archive(current.id)
        message.success('BOM 版本已归档')
        await refreshBomSummary()
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

// ------------------------------------------------------------------ version metadata
const versionEditOpen = ref(false)
const versionEditError = ref<unknown>(null)
const savingVersionEdit = ref(false)
const versionEditForm = reactive({
  version: '',
  note: '',
  design_revision: '',
  doc_url: '',
})

function openVersionEdit(): void {
  if (!version.value) return
  versionEditForm.version = version.value.version
  versionEditForm.note = version.value.note ?? ''
  versionEditForm.design_revision = version.value.design_revision ?? ''
  versionEditForm.doc_url = version.value.doc_url ?? ''
  versionEditError.value = null
  versionEditOpen.value = true
}

async function saveVersionEdit(): Promise<void> {
  if (!version.value) return
  versionEditError.value = null
  if (!versionEditForm.version.trim()) {
    message.warning('版本号不能为空')
    return
  }
  savingVersionEdit.value = true
  try {
    version.value = await bomVersionsApi.update(version.value.id, {
      version: versionEditForm.version.trim(),
      note: versionEditForm.note.trim() || null,
      design_revision: versionEditForm.design_revision.trim() || null,
      doc_url: versionEditForm.doc_url.trim() || null,
      expected_revision: version.value.revision,
    })
    message.success('BOM 版本信息已更新')
    versionEditOpen.value = false
    await refreshBomSummary()
  } catch (err) {
    versionEditError.value = err
  } finally {
    savingVersionEdit.value = false
  }
}

// ------------------------------------------------------------------ item editor
const childVersionOptions = ref<BomChildVersionRef[]>([])
const childVersionLoading = ref(false)
const childVersionError = ref<unknown>(null)

const childVersionSelectOptions = computed(() =>
  childVersionOptions.value
    .filter((option) => option.bom_version_id !== selectedVersionId.value)
    .map((option) => ({
      label: `${option.project_code} / ${option.bom_code}@${option.version}（${bomVersionStateLabel(option.state)}）`,
      value: option.bom_version_id,
    })),
)

async function loadChildVersionOptions(): Promise<void> {
  childVersionLoading.value = true
  childVersionError.value = null
  try {
    childVersionOptions.value = await bomVersionsApi.options({
      limit: 100,
      exclude_version_id: selectedVersionId.value ?? undefined,
    })
  } catch (err) {
    childVersionOptions.value = []
    childVersionError.value = err
  } finally {
    childVersionLoading.value = false
  }
}

const itemModalOpen = ref(false)
const itemModalError = ref<unknown>(null)
const savingItem = ref(false)
const editingItem = ref<BomItemView | null>(null)
const itemForm = reactive({
  part_id: null as string | null,
  designators: '',
  quantity: '',
  unit: '',
  raw_internal_code: '',
  raw_manufacturer: '',
  raw_mpn: '',
  raw_name: '',
  raw_package: '',
  raw_description: '',
  raw_supplier: '',
  raw_supplier_sku: '',
  note: '',
  source: '',
  line_no: '',
  sort_order: '',
  dnp: false,
  enabled: true,
  child_bom_version_id: null as string | null,
})
const itemActionError = ref<unknown>(null)

function openCreateItem(): void {
  editingItem.value = null
  itemForm.part_id = null
  itemForm.designators = ''
  itemForm.quantity = '1'
  itemForm.unit = ''
  itemForm.raw_internal_code = ''
  itemForm.raw_manufacturer = ''
  itemForm.raw_mpn = ''
  itemForm.raw_name = ''
  itemForm.raw_package = ''
  itemForm.raw_description = ''
  itemForm.raw_supplier = ''
  itemForm.raw_supplier_sku = ''
  itemForm.note = ''
  itemForm.source = ''
  itemForm.line_no = ''
  itemForm.sort_order = ''
  itemForm.dnp = false
  itemForm.enabled = true
  itemForm.child_bom_version_id = null
  void loadChildVersionOptions()
  itemModalError.value = null
  itemModalOpen.value = true
}

function openEditItem(item: BomItemView): void {
  editingItem.value = item
  itemForm.part_id = item.part?.id ?? null
  itemForm.designators = item.designators ?? ''
  itemForm.quantity = item.quantity
  itemForm.unit = item.unit
  itemForm.raw_internal_code = item.raw_internal_code ?? ''
  itemForm.raw_manufacturer = item.raw_manufacturer ?? ''
  itemForm.raw_mpn = item.raw_mpn ?? ''
  itemForm.raw_name = item.raw_name ?? ''
  itemForm.raw_package = item.raw_package ?? ''
  itemForm.raw_description = item.raw_description ?? ''
  itemForm.raw_supplier = item.raw_supplier ?? ''
  itemForm.raw_supplier_sku = item.raw_supplier_sku ?? ''
  itemForm.note = item.note ?? ''
  itemForm.source = item.source ?? ''
  itemForm.line_no = item.line_no === null ? '' : String(item.line_no)
  itemForm.sort_order = String(item.sort_order)
  itemForm.dnp = item.dnp
  itemForm.enabled = item.enabled
  itemForm.child_bom_version_id = item.child_bom_version_id
  void loadChildVersionOptions()
  itemModalError.value = null
  itemModalOpen.value = true
}

watch(
  () => itemForm.part_id,
  (value) => {
    if (value) itemForm.child_bom_version_id = null
  },
)

watch(
  () => itemForm.child_bom_version_id,
  (value) => {
    if (value) itemForm.part_id = null
  },
)

function optionalText(value: string): string | null {
  return value.trim() || null
}

async function saveItem(): Promise<void> {
  const current = version.value
  if (!current) return
  itemModalError.value = null
  const quantity = itemForm.quantity.trim()
  if (!isPositiveDecimal(quantity)) {
    message.warning('数量须为大于 0 的合法十进制数')
    return
  }
  if (editingItem.value && !itemForm.unit.trim()) {
    message.warning('计量单位不能为空')
    return
  }
  let sortOrder: number | null = null
  let lineNo: number | null = null
  if (itemForm.line_no.trim()) {
    lineNo = Number(itemForm.line_no.trim())
    if (!Number.isInteger(lineNo) || lineNo < 0) {
      message.warning('源行号须为不小于 0 的整数')
      return
    }
  }
  if (itemForm.sort_order.trim()) {
    sortOrder = Number(itemForm.sort_order.trim())
    if (!Number.isInteger(sortOrder) || sortOrder < 0) {
      message.warning('排序须为不小于 0 的整数')
      return
    }
  }
  const hasIdentification = Boolean(
    itemForm.part_id ||
      itemForm.child_bom_version_id ||
      itemForm.designators.trim() ||
      itemForm.raw_internal_code.trim() ||
      itemForm.raw_mpn.trim() ||
      itemForm.raw_name.trim(),
  )
  if (!hasIdentification) {
    message.warning('请匹配物料，或至少填写位号 / 原始编号 / 型号 / 名称之一')
    return
  }

  const basePayload = {
    part_id: itemForm.child_bom_version_id ? null : itemForm.part_id,
    child_bom_version_id: itemForm.child_bom_version_id,
    designators: optionalText(itemForm.designators),
    quantity,
    raw_internal_code: optionalText(itemForm.raw_internal_code),
    raw_manufacturer: optionalText(itemForm.raw_manufacturer),
    raw_mpn: optionalText(itemForm.raw_mpn),
    raw_name: optionalText(itemForm.raw_name),
    raw_package: optionalText(itemForm.raw_package),
    raw_description: optionalText(itemForm.raw_description),
    raw_supplier: optionalText(itemForm.raw_supplier),
    raw_supplier_sku: optionalText(itemForm.raw_supplier_sku),
    note: optionalText(itemForm.note),
    source: optionalText(itemForm.source),
    line_no: lineNo,
    dnp: itemForm.dnp,
    enabled: itemForm.enabled,
    expected_revision: current.revision,
  }
  savingItem.value = true
  try {
    if (editingItem.value) {
      await bomVersionsApi.updateItem(current.id, editingItem.value.id, {
        ...basePayload,
        unit: itemForm.unit.trim(),
        ...(sortOrder !== null && sortOrder !== editingItem.value.sort_order
          ? { sort_order: sortOrder }
          : {}),
      })
      message.success('BOM 明细已更新')
    } else {
      await bomVersionsApi.createItem(current.id, {
        ...basePayload,
        ...(itemForm.unit.trim() ? { unit: itemForm.unit.trim() } : {}),
        ...(sortOrder !== null ? { sort_order: sortOrder } : {}),
      })
      message.success('BOM 明细已添加')
    }
    itemModalOpen.value = false
    await loadVersion(current.id)
  } catch (err) {
    itemModalError.value = err
  } finally {
    savingItem.value = false
  }
}

function deleteItem(item: BomItemView): void {
  const current = version.value
  if (!current) return
  dialog.warning({
    title: '删除 BOM 明细',
    content: `确定删除${item.designators ? `位号 ${item.designators}` : '该'}明细（${item.part?.internal_code ?? item.raw_internal_code ?? item.raw_mpn ?? item.raw_name ?? ''}）吗？删除后不可恢复。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      itemActionError.value = null
      try {
        await bomVersionsApi.deleteItem(current.id, item.id)
        message.success('BOM 明细已删除')
        await loadVersion(current.id)
      } catch (err) {
        itemActionError.value = err
      }
    },
  })
}

async function matchCandidate(item: BomItemView, partId: string): Promise<void> {
  const current = version.value
  if (!current) return
  itemActionError.value = null
  try {
    await bomVersionsApi.updateItem(current.id, item.id, {
      part_id: partId,
      expected_revision: current.revision,
    })
    message.success('已匹配候选物料')
    await loadVersion(current.id)
  } catch (err) {
    itemActionError.value = err
  }
}

function onBatchSaved(updated: BomVersionDetail): void {
  version.value = updated
  void refreshBomSummary()
}

async function reloadCurrentVersion(): Promise<void> {
  if (!selectedVersionId.value) return
  await loadVersion(selectedVersionId.value)
  await refreshBomSummary()
}

// ------------------------------------------------------------------ snapshot modal
const snapshotItem = ref<BomItemView | null>(null)
const snapshotOpen = computed({
  get: () => snapshotItem.value !== null,
  set: (value: boolean) => {
    if (!value) snapshotItem.value = null
  },
})

function openSnapshot(item: BomItemView): void {
  if (!item.snapshot) return
  snapshotItem.value = item
}

function snapshotParamValue(
  param: NonNullable<BomItemView['snapshot']>['parameters'][number],
): string {
  if (param.value === null || param.value === undefined) return '未设置'
  if (param.data_type === 'boolean') return param.value ? '是' : '否'
  if (param.data_type === 'number') {
    return formatQuantity(String(param.value), param.value_unit ?? param.base_unit)
  }
  return String(param.value)
}

function openAiPartForm(item: BomItemView): void {
  void router.push({
    name: 'part-new',
    query: {
      name: item.raw_name ?? undefined,
      mpn: item.raw_mpn ?? undefined,
      description: item.raw_description ?? undefined,
      package: item.raw_package ?? undefined,
      supplier_sku: item.raw_supplier_sku ?? undefined,
    },
  })
}

function goImport(): void {
  if (!selectedVersionId.value) return
  void router.push({
    name: 'imports',
    query: { import_type: 'bom', bom_version_id: selectedVersionId.value },
  })
}

watch(
  () => route.query.version,
  async (value) => {
    if (!bom.value) return
    const id = typeof value === 'string' ? value : null
    if (!id) {
      const fallback = pickDefaultVersion()
      if (fallback) {
        selectedVersionId.value = fallback
        await loadVersion(fallback)
      }
      return
    }
    if (!bom.value.versions.some((row) => row.id === id)) return
    if (selectedVersionId.value === id && version.value?.id === id) return
    selectedVersionId.value = id
    await loadVersion(id)
  },
)

watch(bomId, () => {
  project.value = null
  version.value = null
  selectedVersionId.value = null
  void loadBom()
})

onMounted(() => {
  void loadBom()
})
</script>

<template>
  <div>
    <PageHeader
      :title="bom ? `${bom.code} · ${bom.name}` : 'BOM 详情'"
      :subtitle="bom ? `项目 ${bom.project_code} · ${bom.project_name}` : '加载中…'"
    >
      <template #extra>
        <NButton
          v-if="bom"
          size="small"
          @click="router.push({ name: 'project-detail', params: { id: bom.project_id } })"
        >
          返回项目
        </NButton>
        <NButton
          v-if="canWrite && projectReady && bom && bom.status === 'active'"
          size="small"
          @click="openBomEdit"
        >
          编辑 BOM 信息
        </NButton>
        <NButton
          v-if="canWrite && bom"
          size="small"
          :secondary="bom.status === 'archived'"
          @click="toggleBomArchive"
        >
          {{ bom.status === 'archived' ? '恢复 BOM' : '归档 BOM' }}
        </NButton>
        <NButton
          v-if="canWrite && projectReady && bom && bom.status === 'active'"
          size="small"
          type="primary"
          @click="openVersionModal"
        >
          新建版本
        </NButton>
      </template>
    </PageHeader>

    <ErrorAlert :error="error" title="BOM 加载失败" />
    <div v-if="error" class="ps-actions" style="margin-top: 10px">
      <NButton size="small" @click="loadBom">重试</NButton>
    </div>
    <div v-if="loading && !bom" class="ps-card ps-empty">加载中…</div>

    <template v-if="bom">
      <div v-if="actionError" style="margin-bottom: 12px">
        <ErrorAlert :error="actionError" title="版本操作失败" />
      </div>
      <div v-if="!canWrite" class="ps-hint-box" style="margin-bottom: 12px">
        当前账号没有 BOM 编辑权限（bom.write），仅可查看 BOM、版本、缺料分析与导出。
      </div>
      <div v-if="projectArchived" class="ps-hint-box" style="margin-bottom: 12px">
        所属项目已归档：BOM 版本为只读，不能新建版本、编辑明细、发布或归档；可继续查看、分析缺料、导出和转采购申请。
      </div>
      <div v-if="bom.status === 'archived'" class="ps-hint-box" style="margin-bottom: 12px">
        该 BOM 已归档：不能新建版本、编辑明细或发布；仍可查看版本、父级引用、子版本升级影响、缺料分析和导出。
      </div>
      <ErrorAlert
        v-if="projectError"
        :error="projectError"
        title="项目状态加载失败"
        style="margin-bottom: 12px"
      />

      <div class="ps-card">
        <div class="ps-section-title">
          <span>BOM 工程信息</span>
          <StatusTag kind="bomStatus" :value="bom.status" />
        </div>
        <dl class="ps-kv">
          <dt>BOM 类型</dt>
          <dd>{{ bomTypeLabel(bom.bom_type) }}</dd>
          <dt>当前版本</dt>
          <dd>{{ bom.current_version || '—' }}</dd>
          <dt>设计版本</dt>
          <dd>{{ bom.design_revision || '—' }}</dd>
          <dt>PCB 版本</dt>
          <dd>{{ bom.pcb_revision || '—' }}</dd>
          <dt>维护人</dt>
          <dd>{{ bom.maintainer_username || '未指定' }}</dd>
          <dt>描述</dt>
          <dd style="white-space: pre-wrap">{{ bom.description || '—' }}</dd>
          <dt>资料链接</dt>
          <dd class="ps-wrap">
            <div v-if="bom.git_url">
              代码：<a class="ps-link" :href="bom.git_url" target="_blank" rel="noopener noreferrer">{{ bom.git_url }}</a>
            </div>
            <div v-if="bom.eda_url">
              EDA：<a class="ps-link" :href="bom.eda_url" target="_blank" rel="noopener noreferrer">{{ bom.eda_url }}</a>
            </div>
            <div v-if="bom.doc_url">
              文档：<a class="ps-link" :href="bom.doc_url" target="_blank" rel="noopener noreferrer">{{ bom.doc_url }}</a>
            </div>
            <span v-if="!bom.git_url && !bom.eda_url && !bom.doc_url" class="ps-muted">—</span>
          </dd>
          <dt>创建 / 更新</dt>
          <dd>{{ formatDateTime(bom.created_at) }} · {{ bom.created_by_username || '—' }} / {{ formatDateTime(bom.updated_at) }}</dd>
        </dl>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>版本</span>
          <div class="ps-row">
            <NButton
              v-if="selectedVersionId"
              size="small"
              tag="a"
              :href="bomCsvHref"
              secondary
            >
              导出 BOM CSV
            </NButton>
            <NButton
              v-if="selectedVersionId"
              size="small"
              tag="a"
              :href="bomXlsxHref"
              secondary
            >
              导出 BOM XLSX
            </NButton>
            <NButton
              v-if="selectedVersionId"
              size="small"
              tag="a"
              :href="bomExplodedCsvHref"
              secondary
            >
              导出层级 BOM CSV
            </NButton>
            <NButton
              v-if="selectedVersionId"
              size="small"
              tag="a"
              :href="bomExplodedXlsxHref"
              secondary
            >
              导出层级 BOM XLSX
            </NButton>
            <NButton
              v-if="selectedVersionId && bom.versions.length > 1"
              size="small"
              secondary
              @click="diffOpen = true"
            >
              版本差异
            </NButton>
          </div>
        </div>
        <div v-if="!bom.versions.length" class="ps-empty">
          该 BOM 尚无版本。
          <template v-if="canWrite && projectReady">
            点击右上角“新建版本”创建草稿版本。
          </template>
        </div>
        <template v-else>
          <div class="ps-toolbar">
            <div class="ps-field" style="min-width: 240px; max-width: 380px">
              <label class="ps-field-label">选择版本</label>
              <NSelect
                :value="selectedVersionId"
                :options="versionOptions"
                placeholder="选择版本"
                @update:value="selectVersion"
              />
            </div>
            <NButton
              v-if="version?.state === 'draft' && versionActionAllowed"
              type="primary"
              :loading="versionLoading"
              @click="confirmRelease"
            >
              发布版本
            </NButton>
            <NButton
              v-if="
                version &&
                version.state !== 'archived' &&
                versionActionAllowed
              "
              secondary
              type="warning"
              :loading="versionLoading"
              @click="confirmArchiveVersion"
            >
              归档版本
            </NButton>
            <NButton
              v-if="editingAllowed && version && version.state === 'draft'"
              secondary
              type="primary"
              @click="goImport"
            >
              导入 BOM 明细
            </NButton>
            <NButton
              v-if="version && version.state === 'draft' && projectReady"
              secondary
              @click="openVersionEdit"
            >
              编辑版本信息
            </NButton>
          </div>
          <ErrorAlert :error="versionError" title="BOM 版本加载失败" style="margin-top: 10px" />
          <div v-if="versionLoading && !version" class="ps-empty">版本加载中…</div>
          <template v-if="version">
            <div class="ps-row" style="margin-top: 6px">
              <StatusTag kind="bomVersion" :value="version.state" />
              <span class="ps-muted">
                创建：{{ formatDateTime(version.created_at) }} ·
                {{ version.created_by_username || '—' }}
              </span>
              <span v-if="version.released_at" class="ps-muted">
                发布：{{ formatDateTime(version.released_at) }} ·
                {{ version.released_by_username || '—' }}
              </span>
              <span v-if="version.archived_at" class="ps-muted">
                归档：{{ formatDateTime(version.archived_at) }}
              </span>
            </div>
            <div v-if="version.note" class="ps-hint-box" style="margin-top: 10px">
              版本说明：{{ version.note }}
            </div>
            <div class="ps-hint-box" style="margin-top: 10px">
              上一版本：{{ version.previous_version || '—' }} · 设计版本：
              {{ version.design_revision || '—' }} · 内容修订号：{{ version.revision }}
              <template v-if="version.doc_url">
                · <a class="ps-link" :href="version.doc_url" target="_blank" rel="noopener noreferrer">版本文档</a>
              </template>
            </div>
            <div
              v-if="version.state !== 'draft'"
              class="ps-hint-box"
              style="margin-top: 10px"
            >
              {{
                version.state === 'released'
                  ? '该版本已发布：明细只读，匹配物料的身份与参数已按发布时点保存为快照。'
                  : '该版本已归档：只读保留。'
              }}
            </div>
            <div v-else-if="canWrite && !projectReady && !projectArchived && !projectError" class="ps-hint-box" style="margin-top: 10px">
              正在加载项目状态，写操作暂时禁用。
            </div>
          </template>
        </template>
      </div>

      <template v-if="version">
        <div class="ps-card">
          <div class="ps-section-title">
            <span>BOM 明细（{{ version.items.length }}）</span>
            <div class="ps-row">
              <NButton
                v-if="editingAllowed"
                size="small"
                secondary
                type="primary"
                @click="batchOpen = true"
              >
                批量编辑
              </NButton>
              <NButton
                v-if="editingAllowed"
                size="small"
                type="primary"
                @click="openCreateItem"
              >
                添加明细
              </NButton>
            </div>
          </div>
          <ErrorAlert :error="itemActionError" title="BOM 明细操作失败" style="margin-bottom: 10px" />
          <div v-if="version.items.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th class="ps-num">排序</th>
                  <th>位号</th>
                  <th>状态</th>
                  <th class="ps-num">数量 / 单位</th>
                  <th>匹配物料</th>
                  <th>原始字段 / 候选</th>
                  <th>快照</th>
                  <th v-if="editingAllowed">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in version.items" :key="item.id">
                  <td class="ps-num">{{ item.sort_order }}</td>
                  <td class="ps-wrap">
                    <div>{{ item.designators || '—' }}</div>
                    <div v-if="item.designator_count" class="ps-muted">
                      {{ item.designator_count }} 个位号
                      <template v-if="item.designator_count <= 8">
                        ：{{ item.designator_list.join(', ') }}
                      </template>
                    </div>
                  </td>
                  <td>
                    <StatusTag v-if="item.dnp" kind="custom" value="DNP" />
                    <StatusTag v-if="!item.enabled" kind="custom" value="停用" />
                    <span v-if="!item.dnp && item.enabled" class="ps-muted">正常</span>
                  </td>
                  <td class="ps-num">
                    {{ formatQuantity(item.quantity, item.unit) }}
                    <div class="ps-muted">小数位 {{ item.quantity_scale }}</div>
                  </td>
                  <td class="ps-wrap">
                    <template v-if="item.part">
                      <RouterLink
                        class="ps-link ps-mono"
                        :to="{ name: 'part-detail', params: { id: item.part.id } }"
                      >
                        {{ item.part.internal_code }}
                      </RouterLink>
                      <StatusTag kind="part" :value="item.part.status" />
                      <div>{{ item.part.name }}</div>
                      <div class="ps-muted">
                        {{ item.part.manufacturer_name ?? '—' }} / {{ item.part.mpn ?? '—' }}
                      </div>
                      <div class="ps-muted">
                        基准单位 {{ item.part.base_unit }}
                      </div>
                    </template>
                    <template v-else-if="item.child_version">
                      <div>
                        <RouterLink
                          class="ps-link"
                          :to="{
                            name: 'bom-detail',
                            params: { id: item.child_version.bom_id },
                            query: { version: item.child_version.bom_version_id },
                          }"
                        >
                          子 BOM {{ item.child_version.project_code }}/{{
                            item.child_version.bom_code
                          }}@{{ item.child_version.version }}
                        </RouterLink>
                        <StatusTag kind="bomVersion" :value="item.child_version.state" />
                      </div>
                      <div class="ps-muted">{{ item.child_version.bom_name }}</div>
                      <div class="ps-muted">项目：{{ item.child_version.project_name }}</div>
                    </template>
                    <span v-else class="ps-muted">未匹配物料</span>
                  </td>
                  <td class="ps-wrap">
                    <div v-if="item.raw_internal_code" class="ps-muted">
                      编号：{{ item.raw_internal_code }}
                    </div>
                    <div v-if="item.raw_mpn" class="ps-muted">
                      型号：{{ item.raw_mpn }}
                    </div>
                    <div v-if="item.raw_manufacturer" class="ps-muted">
                      制造商：{{ item.raw_manufacturer }}
                    </div>
                    <div v-if="item.raw_name" class="ps-muted">名称：{{ item.raw_name }}</div>
                    <div v-if="item.raw_package" class="ps-muted">
                      封装：{{ item.raw_package }}
                    </div>
                    <div v-if="item.raw_description" class="ps-muted">
                      描述：{{ item.raw_description }}
                    </div>
                    <div v-if="item.raw_supplier || item.raw_supplier_sku" class="ps-muted">
                      供应商：{{ item.raw_supplier || '—' }} / {{ item.raw_supplier_sku || '—' }}
                    </div>
                    <div v-if="item.note" class="ps-muted">备注：{{ item.note }}</div>
                    <div v-if="item.source || item.line_no !== null" class="ps-muted">
                      来源：{{ item.source || '—' }}<template v-if="item.line_no !== null"> / 行 {{ item.line_no }}</template>
                    </div>
                    <div
                      v-if="
                        !item.raw_internal_code &&
                        !item.raw_mpn &&
                        !item.raw_manufacturer &&
                        !item.raw_name &&
                        !item.raw_package &&
                        !item.raw_description &&
                        !item.raw_supplier &&
                        !item.raw_supplier_sku
                      "
                      class="ps-muted"
                    >
                      —
                    </div>
                    <div v-if="item.warnings.length" class="ps-muted" style="color: var(--ps-warning)">
                      校验提示：{{ item.warnings.join('、') }}
                    </div>
                    <div
                      v-if="!item.part && item.candidates.length"
                      style="margin-top: 6px"
                    >
                      <div class="ps-muted">候选物料（需人工确认）：</div>
                      <div
                        v-for="candidate in item.candidates"
                        :key="candidate.id"
                        class="ps-row"
                        style="margin-top: 4px"
                      >
                        <span class="ps-mono">{{ candidate.internal_code }}</span>
                        <span>{{ candidate.name }}</span>
                        <span class="ps-muted">
                          {{ candidate.manufacturer_name ?? '—' }} / {{ candidate.mpn ?? '—' }}
                        </span>
                        <NButton
                          v-if="editingAllowed"
                          size="tiny"
                          type="primary"
                          secondary
                          @click="matchCandidate(item, candidate.id)"
                        >
                          匹配
                        </NButton>
                      </div>
                    </div>
                    <div v-if="!item.part && canEditPart" style="margin-top: 6px">
                      <NButton size="tiny" secondary @click="openAiPartForm(item)">
                        AI 建档 / 候选推荐
                      </NButton>
                      <span class="ps-muted" style="margin-left: 6px">
                        带入原始型号、描述与供应商料号，由 AI 生成候选后人工确认
                      </span>
                    </div>
                    <div
                      v-else-if="!item.part"
                      class="ps-muted"
                      style="margin-top: 4px"
                    >
                      暂无候选物料，请在编辑中手动搜索匹配。
                    </div>
                  </td>
                  <td class="ps-wrap">
                    <template v-if="item.snapshot">
                      <NButton size="tiny" secondary @click="openSnapshot(item)">
                        查看快照
                      </NButton>
                      <div class="ps-muted">{{ formatDateTime(item.snapshot.captured_at) }}</div>
                    </template>
                    <template v-else-if="item.child_snapshot">
                      <div class="ps-muted">
                        子 BOM 快照：{{ item.child_snapshot.item_count }} 项 ·
                        {{ item.child_snapshot.state }}
                      </div>
                      <div class="ps-muted">
                        {{ formatDateTime(item.child_snapshot.captured_at) }}
                      </div>
                    </template>
                    <span v-else class="ps-muted">
                      {{
                        version.state === 'released'
                          ? item.child_bom_version_id
                            ? '子 BOM（无快照）'
                            : '未匹配（无快照）'
                          : '发布后生成'
                      }}
                    </span>
                  </td>
                  <td v-if="editingAllowed" class="ps-nowrap">
                    <div class="ps-actions">
                      <button type="button" class="ps-link" @click="openEditItem(item)">
                        编辑
                      </button>
                      <button type="button" class="ps-link" @click="deleteItem(item)">
                        删除
                      </button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ps-empty">
            该版本暂无明细。
            <template v-if="editingAllowed">可手动添加明细，或前往导入页批量导入。</template>
          </div>
          <div v-if="editingAllowed" class="ps-hint-box" style="margin-top: 10px">
            仅草稿版本可编辑明细。位号在同一版本内不可重复，支持 R1-R3 范围写法；DNP 行保留但不计入缺料需求；
            子 BOM 只能引用已发布或已归档版本，发布父版本时会锁定子版本并保存快照。未匹配明细会保留原始字段，并在缺料分析中列为待处理。
          </div>
        </div>

        <div class="ps-card" style="margin-top: 0">
          <div class="ps-section-title">
            <span>BOM 导出</span>
            <span class="ps-muted">展开/聚合导出必须指定制作数量；实际用料默认排除 DNP 与停用行</span>
          </div>
          <div class="ps-row" style="align-items: flex-end">
            <div class="ps-field" style="max-width: 180px">
              <label class="ps-field-label">制作数量</label>
              <NInputNumber
                v-model:value="exportPlannedQuantity"
                :min="1"
                :precision="0"
                :show-button="false"
                style="width: 100%"
              />
            </div>
            <NButton size="small" tag="a" :href="bomCsvHref" secondary>原始 BOM CSV</NButton>
            <NButton size="small" tag="a" :href="bomXlsxHref" secondary>原始 BOM XLSX</NButton>
            <NButton size="small" tag="a" :href="bomExplodedCsvHref" secondary>层级 BOM CSV</NButton>
            <NButton size="small" tag="a" :href="bomExplodedXlsxHref" secondary>层级 BOM XLSX</NButton>
            <NButton size="small" tag="a" :href="bomLeafCsvHref" secondary>展开 BOM CSV</NButton>
            <NButton size="small" tag="a" :href="bomLeafXlsxHref" secondary>展开 BOM XLSX</NButton>
            <NButton size="small" tag="a" :href="bomAggregateCsvHref" secondary>聚合 CSV</NButton>
            <NButton size="small" tag="a" :href="bomAggregateXlsxHref" secondary>聚合 XLSX</NButton>
          </div>
        </div>

        <BomValidationPanel :version-id="version.id" :revision="version.revision" />
        <BomTreePanel :version-id="version.id" :revision="version.revision" />
        <BomWhereUsedPanel :bom-id="bom.id" :version-id="version.id" />
        <BomUpgradePanel
          :version-id="version.id"
          :revision="version.revision"
          :can-edit="editingAllowed"
          @saved="reloadCurrentVersion"
        />

        <BomShortagePanel :version-id="version.id" :can-convert="canPurchase" />

        <BomBatchEditModal
          v-model:show="batchOpen"
          :version="version"
          @saved="onBatchSaved"
        />
        <BomDiffModal
          v-model:show="diffOpen"
          :version-id="version.id"
          :current-version="version.version"
          :versions="bom?.versions ?? []"
        />
      </template>
    </template>

    <NModal
      v-model:show="bomModalOpen"
      preset="card"
      title="编辑 BOM 信息"
      :style="{ width: 'min(520px, calc(100vw - 24px))' }"
      :mask-closable="!savingBom"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="bomError" title="保存 BOM 失败" />
        <div class="ps-field">
          <label class="ps-field-label">BOM 编号（必填）</label>
          <NInput v-model:value="bomForm.code" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">BOM 名称（必填）</label>
          <NInput v-model:value="bomForm.name" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">BOM 类型</label>
          <NSelect v-model:value="bomForm.bom_type" :options="bomTypeOptions" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">描述</label>
          <NInput
            v-model:value="bomForm.description"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 5 }"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">设计版本</label>
          <NInput v-model:value="bomForm.design_revision" placeholder="例如 REV-A" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">PCB 版本</label>
          <NInput v-model:value="bomForm.pcb_revision" placeholder="例如 PCB-01" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">维护人</label>
          <NSelect
            v-model:value="bomForm.maintainer_id"
            :options="maintainerSelectOptions"
            :loading="maintainerLoading"
            clearable
            filterable
            placeholder="未指定"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">代码仓库链接</label>
          <NInput v-model:value="bomForm.git_url" placeholder="https://…" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">EDA 工程链接</label>
          <NInput v-model:value="bomForm.eda_url" placeholder="https://…" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">文档链接</label>
          <NInput v-model:value="bomForm.doc_url" placeholder="https://…" />
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="savingBom" @click="bomModalOpen = false">取消</NButton>
          <NButton type="primary" :loading="savingBom" @click="saveBom">保存</NButton>
        </div>
      </div>
    </NModal>

    <NModal
      v-model:show="versionModalOpen"
      preset="card"
      title="新建 BOM 版本"
      :style="{ width: 'min(520px, calc(100vw - 24px))' }"
      :mask-closable="!creatingVersion"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="versionModalError" title="创建版本失败" />
        <div class="ps-field">
          <label class="ps-field-label">版本号（必填）</label>
          <NInput v-model:value="versionForm.version" placeholder="例如 V1.0、REV-B" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">复制来源版本（可选）</label>
          <NSelect
            v-model:value="versionForm.copy_from_version_id"
            :options="copyOptions"
            placeholder="不复制，创建空版本"
            clearable
          />
          <span class="ps-muted">
            选择后会将来源版本的明细复制到新草稿版本，并保留历史发布快照与原明细身份（修订已发布版本后仍可追溯）。
          </span>
        </div>
        <div class="ps-field">
          <label class="ps-field-label">上一版本（可选）</label>
          <NSelect
            v-model:value="versionForm.previous_version_id"
            :options="copyOptions"
            placeholder="不指定"
            clearable
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">版本设计版本（可选）</label>
          <NInput v-model:value="versionForm.design_revision" placeholder="例如 REV-B" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">版本文档链接（可选）</label>
          <NInput v-model:value="versionForm.doc_url" placeholder="https://…" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">版本说明（可选）</label>
          <NInput
            v-model:value="versionForm.note"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 4 }"
            placeholder="例如 增加保护电路、替换停产器件"
          />
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="creatingVersion" @click="versionModalOpen = false">取消</NButton>
          <NButton type="primary" :loading="creatingVersion" @click="createVersion">
            创建
          </NButton>
        </div>
      </div>
    </NModal>

    <NModal
      v-model:show="versionEditOpen"
      preset="card"
      title="编辑 BOM 版本信息"
      :style="{ width: 'min(520px, calc(100vw - 24px))' }"
      :mask-closable="!savingVersionEdit"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="versionEditError" title="保存版本信息失败" />
        <div class="ps-field">
          <label class="ps-field-label">版本号（必填）</label>
          <NInput v-model:value="versionEditForm.version" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">版本设计版本（可选）</label>
          <NInput v-model:value="versionEditForm.design_revision" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">版本文档链接（可选）</label>
          <NInput v-model:value="versionEditForm.doc_url" placeholder="https://…" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">版本说明（可选）</label>
          <NInput
            v-model:value="versionEditForm.note"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 5 }"
          />
        </div>
        <div class="ps-hint-box">
          只有草稿版本可以修改版本号与说明；发布后版本内容与元数据均锁定，仅可归档。
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="savingVersionEdit" @click="versionEditOpen = false">
            取消
          </NButton>
          <NButton type="primary" :loading="savingVersionEdit" @click="saveVersionEdit">
            保存
          </NButton>
        </div>
      </div>
    </NModal>

    <NModal
      v-model:show="itemModalOpen"
      preset="card"
      :title="editingItem ? '编辑 BOM 明细' : '添加 BOM 明细'"
      :style="{ width: 'min(760px, calc(100vw - 24px))' }"
      :mask-closable="!savingItem"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="itemModalError" title="保存 BOM 明细失败" />
        <div class="ps-form-grid">
          <div class="ps-field ps-span-2">
            <label class="ps-field-label">
              匹配物料（可选；选择子 BOM 或清空可取消匹配）
            </label>
            <PartSelect
              v-model="itemForm.part_id"
              placeholder="搜索物料编号或名称"
              :disabled="Boolean(itemForm.child_bom_version_id)"
            />
          </div>
          <div class="ps-field ps-span-2">
            <label class="ps-field-label">
              子 BOM 版本（可选；只能选择已发布或已归档版本）
            </label>
            <NSelect
              v-model:value="itemForm.child_bom_version_id"
              :options="childVersionSelectOptions"
              :loading="childVersionLoading"
              clearable
              filterable
              placeholder="搜索子 BOM 版本或留空"
            />
            <ErrorAlert
              v-if="childVersionError"
              :error="childVersionError"
              title="子 BOM 版本选项加载失败"
            />
          </div>
          <div class="ps-field ps-span-2">
            <label class="ps-field-label">DNP（Do Not Populate，不贴片）与启用状态</label>
            <div class="ps-row">
              <NSwitch v-model:value="itemForm.dnp" />
              <span class="ps-muted">DNP 不计入缺料需求</span>
              <NSwitch v-model:value="itemForm.enabled" />
              <span class="ps-muted">启用明细（停用行不计入缺料需求）</span>
            </div>
          </div>
          <div class="ps-field">
            <label class="ps-field-label">位号</label>
            <NInput
              v-model:value="itemForm.designators"
              placeholder="例如 C1, C2, C3 或 R1-R3"
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">数量（必填）</label>
            <NInput v-model:value="itemForm.quantity" placeholder="例如 2 或 0.5" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">计量单位（新建留空时取物料单位或 pcs）</label>
            <NInput v-model:value="itemForm.unit" placeholder="例如 pcs、g、m" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">排序（可选，非负整数）</label>
            <NInput v-model:value="itemForm.sort_order" placeholder="留空则追加到末尾" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">原始内部编号</label>
            <NInput v-model:value="itemForm.raw_internal_code" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">原始制造商</label>
            <NInput v-model:value="itemForm.raw_manufacturer" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">原始型号（MPN）</label>
            <NInput v-model:value="itemForm.raw_mpn" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">原始名称</label>
            <NInput v-model:value="itemForm.raw_name" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">原始封装</label>
            <NInput v-model:value="itemForm.raw_package" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">原始描述</label>
            <NInput v-model:value="itemForm.raw_description" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">原始供应商</label>
            <NInput v-model:value="itemForm.raw_supplier" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">原始供应商料号</label>
            <NInput v-model:value="itemForm.raw_supplier_sku" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">数据来源</label>
            <NInput v-model:value="itemForm.source" placeholder="例如 Altium / KiCad" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">源行号</label>
            <NInput v-model:value="itemForm.line_no" placeholder="可选，非负整数" />
          </div>
          <div class="ps-field ps-span-2">
            <label class="ps-field-label">备注</label>
            <NInput v-model:value="itemForm.note" placeholder="不影响计算，可记录工程说明" />
          </div>
        </div>
        <div class="ps-hint-box">
          未匹配物料或子 BOM 时必须至少保留一个原始标识字段（编号、型号或名称）。数量使用十进制字符串，最多 9 位小数。
          位号支持逗号/空格分隔和 R1-R3 范围写法。子 BOM 只能引用已发布或已归档版本，计量单位为 pcs/assembly 等计数单位。
          选择子 BOM 时会自动清除物料匹配。单位与物料基准单位不一致时，缺料分析会尝试按单位族精确换算。
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="savingItem" @click="itemModalOpen = false">取消</NButton>
          <NButton type="primary" :loading="savingItem" @click="saveItem">保存</NButton>
        </div>
      </div>
    </NModal>

    <NModal
      v-model:show="snapshotOpen"
      preset="card"
      title="发布快照"
      :style="{ width: 'min(760px, calc(100vw - 24px))' }"
    >
      <div v-if="snapshotItem?.snapshot" class="ps-stack" style="gap: 12px">
        <div class="ps-muted">
          快照捕获时间：{{ formatDateTime(snapshotItem.snapshot.captured_at) }}。以下为发布时点的物料身份与参数，
          后续修改物料档案不会影响该版本。
        </div>
        <dl class="ps-kv">
          <dt>内部编号</dt>
          <dd class="ps-mono">{{ snapshotItem.snapshot.part.internal_code }}</dd>
          <dt>名称</dt>
          <dd>{{ snapshotItem.snapshot.part.name }}</dd>
          <dt>分类</dt>
          <dd>{{ snapshotItem.snapshot.part.category_name }}</dd>
          <dt>制造商 / 型号</dt>
          <dd>
            {{ snapshotItem.snapshot.part.manufacturer_name ?? '—' }} /
            <span class="ps-mono">{{ snapshotItem.snapshot.part.mpn ?? '—' }}</span>
          </dd>
          <dt>封装</dt>
          <dd>{{ snapshotItem.snapshot.part.package ?? '—' }}</dd>
          <dt>计量单位 / 精度</dt>
          <dd>
            {{ snapshotItem.snapshot.part.base_unit }} / 小数位
            {{ snapshotItem.snapshot.part.quantity_scale }}
          </dd>
          <dt>档案状态</dt>
          <dd>{{ snapshotItem.snapshot.part.status }}</dd>
          <dt>标签</dt>
          <dd>{{ snapshotItem.snapshot.part.tags.join('、') || '—' }}</dd>
          <dt>描述</dt>
          <dd style="white-space: pre-wrap">{{ snapshotItem.snapshot.part.description || '—' }}</dd>
        </dl>
        <div>
          <div class="ps-section-title"><span>参数快照</span></div>
          <div v-if="snapshotItem.snapshot.parameters.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>参数</th>
                  <th>值</th>
                  <th>类型</th>
                  <th>来源分类</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="param in snapshotItem.snapshot.parameters"
                  :key="param.definition_id"
                >
                  <td>
                    <div>{{ param.label }}</div>
                    <div class="ps-muted ps-mono">{{ param.key }}</div>
                  </td>
                  <td class="ps-wrap">{{ snapshotParamValue(param) }}</td>
                  <td>{{ parameterTypeLabel(param.data_type) }}</td>
                  <td>
                    {{ param.source_category_name }}
                    <span v-if="param.inherited" class="ps-muted">（继承）</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ps-empty">该物料在发布时没有参数值</div>
        </div>
      </div>
    </NModal>
  </div>
</template>
