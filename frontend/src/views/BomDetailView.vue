<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NAlert,
  NButton,
  NInput,
  NModal,
  NSelect,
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
  BomItemView,
  BomVersionDetail,
  BomView,
  ProjectDetail,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import PartSelect from '@/components/PartSelect.vue'
import StatusTag from '@/components/StatusTag.vue'
import BomShortagePanel from '@/components/project/BomShortagePanel.vue'
import { useAuthStore } from '@/stores/auth'
import {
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

function bomExportUrl(format: 'csv' | 'xlsx'): string {
  return exportUrl('bom', { bom_version_id: selectedVersionId.value ?? undefined, format })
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
const bomForm = reactive({ code: '', name: '' })

function openBomEdit(): void {
  if (!bom.value) return
  bomForm.code = bom.value.code
  bomForm.name = bom.value.name
  bomError.value = null
  bomModalOpen.value = true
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

// ------------------------------------------------------------------ version create
const versionModalOpen = ref(false)
const versionModalError = ref<unknown>(null)
const creatingVersion = ref(false)
const versionForm = reactive<{ version: string; copy_from_version_id: string | null }>({
  version: '',
  copy_from_version_id: null,
})

function openVersionModal(): void {
  versionForm.version = ''
  versionForm.copy_from_version_id = selectedVersionId.value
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

// ------------------------------------------------------------------ item editor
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
  sort_order: '',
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
  itemForm.sort_order = ''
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
  itemForm.sort_order = String(item.sort_order)
  itemModalError.value = null
  itemModalOpen.value = true
}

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
  if (itemForm.sort_order.trim()) {
    sortOrder = Number(itemForm.sort_order.trim())
    if (!Number.isInteger(sortOrder) || sortOrder < 0) {
      message.warning('排序须为不小于 0 的整数')
      return
    }
  }
  const hasIdentification = Boolean(
    itemForm.part_id ||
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
    part_id: itemForm.part_id,
    designators: optionalText(itemForm.designators),
    quantity,
    raw_internal_code: optionalText(itemForm.raw_internal_code),
    raw_manufacturer: optionalText(itemForm.raw_manufacturer),
    raw_mpn: optionalText(itemForm.raw_mpn),
    raw_name: optionalText(itemForm.raw_name),
    raw_package: optionalText(itemForm.raw_package),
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
    await bomVersionsApi.updateItem(current.id, item.id, { part_id: partId })
    message.success('已匹配候选物料')
    await loadVersion(current.id)
  } catch (err) {
    itemActionError.value = err
  }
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
          v-if="canWrite && projectReady && bom"
          size="small"
          @click="openBomEdit"
        >
          编辑 BOM 信息
        </NButton>
        <NButton
          v-if="canWrite && projectReady && bom"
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
      <ErrorAlert
        v-if="projectError"
        :error="projectError"
        title="项目状态加载失败"
        style="margin-bottom: 12px"
      />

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
            <NButton
              v-if="editingAllowed"
              size="small"
              type="primary"
              @click="openCreateItem"
            >
              添加明细
            </NButton>
          </div>
          <ErrorAlert :error="itemActionError" title="BOM 明细操作失败" style="margin-bottom: 10px" />
          <div v-if="version.items.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th class="ps-num">排序</th>
                  <th>位号</th>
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
                  <td class="ps-wrap">{{ item.designators || '—' }}</td>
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
                    <div
                      v-if="
                        !item.raw_internal_code &&
                        !item.raw_mpn &&
                        !item.raw_manufacturer &&
                        !item.raw_name &&
                        !item.raw_package
                      "
                      class="ps-muted"
                    >
                      —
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
                    <span v-else class="ps-muted">{{ version.state === 'released' ? '未匹配（无快照）' : '发布后生成' }}</span>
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
            仅草稿版本可编辑明细。位号在同一版本内不可重复；未匹配明细会保留原始字段，并在缺料分析中列为待处理。
          </div>
        </div>

        <BomShortagePanel :version-id="version.id" :can-convert="canPurchase" />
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
            选择后会将来源版本的明细复制到新草稿版本（不含发布快照）。
          </span>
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
            <label class="ps-field-label">匹配物料（可选；清空可取消匹配）</label>
            <PartSelect v-model="itemForm.part_id" placeholder="搜索物料编号或名称" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">位号</label>
            <NInput v-model:value="itemForm.designators" placeholder="例如 C1, C2, C3" />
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
        </div>
        <div class="ps-hint-box">
          未匹配时必须至少保留一个原始标识字段（编号、型号或名称）。数量使用十进制字符串，最多 9 位小数。
          单位与物料基准单位不一致时，缺料分析会尝试按单位族精确换算。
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
