<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NAlert,
  NButton,
  NCheckbox,
  NInput,
  NSelect,
  NTag,
  useMessage,
} from 'naive-ui'
import { useRouter } from 'vue-router'

import { categoriesApi, directoryApi, partsApi } from '@/api/endpoints'
import type {
  BulkEditChanges,
  BulkEditCommitResult,
  BulkEditItemView,
  BulkEditPreview,
  BulkEditRequest,
  CategoryView,
  ManufacturerView,
} from '@/api/types'
import CategoryTreeSelect from '@/components/CategoryTreeSelect.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import { useBulkSelectionStore, type BulkSelectionTarget } from '@/stores/bulkSelection'

const router = useRouter()
const message = useMessage()
const bulk = useBulkSelectionStore()

const targets = ref<BulkSelectionTarget[]>(bulk.targets.map((item) => ({ ...item })))
const categories = ref<CategoryView[]>([])
const manufacturers = ref<ManufacturerView[]>([])

const changesForm = reactive({
  enableCategory: false,
  categoryId: null as string | null,
  enableManufacturer: false,
  manufacturerId: null as string | null,
  enablePackage: false,
  package: '',
  enableStatus: false,
  status: 'active' as 'active' | 'inactive',
})

const preview = ref<BulkEditPreview | null>(null)
const commitResult = ref<BulkEditCommitResult | null>(null)
const previewError = ref<unknown>(null)
const commitError = ref<unknown>(null)
const previewing = ref(false)
const committing = ref(false)
const committed = ref(false)

const BULK_ERROR_LABELS: Record<string, string> = {
  revision_conflict: '物料版本已变化，请返回列表重新选择',
  part_archived: '物料已归档，不能批量编辑',
  category_change_requires_parameter_edit: '物料已有动态参数值，不能批量更改分类',
  required_parameters_missing: '目标分类存在必填参数，不能批量更改分类',
  manufacturer_disabled: '目标制造商已停用',
  category_disabled: '目标分类已停用',
}

const manufacturerOptions = computed(() =>
  manufacturers.value.map((item) => ({
    label: item.status === 'active' ? item.name : `${item.name}（已停用）`,
    value: item.id,
    disabled: item.status !== 'active',
  })),
)

const statusOptions = [
  { label: '启用', value: 'active' },
  { label: '停用', value: 'inactive' },
]

const selectionKey = computed(() =>
  JSON.stringify({
    targetIds: targets.value.map((item) => item.part_id),
    enableCategory: changesForm.enableCategory,
    categoryId: changesForm.categoryId,
    enableManufacturer: changesForm.enableManufacturer,
    manufacturerId: changesForm.manufacturerId,
    enablePackage: changesForm.enablePackage,
    package: changesForm.package,
    enableStatus: changesForm.enableStatus,
    status: changesForm.status,
  }),
)

watch(selectionKey, () => {
  if (committed.value) return
  preview.value = null
  commitResult.value = null
  previewError.value = null
  commitError.value = null
})

function categoryLabel(categoryId: unknown): string {
  if (typeof categoryId !== 'string') return '—'
  const category = categories.value.find((item) => item.id === categoryId)
  return category ? category.path.join(' / ') : categoryId
}

function manufacturerLabel(manufacturerId: unknown): string {
  if (manufacturerId === null || manufacturerId === undefined) return '（清空制造商）'
  if (typeof manufacturerId !== 'string') return '—'
  return manufacturers.value.find((item) => item.id === manufacturerId)?.name ?? manufacturerId
}

function valueLabel(field: string, value: unknown): string {
  if (field === 'category_id') return categoryLabel(value)
  if (field === 'manufacturer_id') return manufacturerLabel(value)
  if (field === 'package') return value ? String(value) : '（空）'
  if (field === 'status') {
    return { active: '启用', inactive: '停用', archived: '已归档' }[String(value)] ?? String(value)
  }
  return value === null || value === undefined || value === '' ? '—' : String(value)
}

const FIELD_LABELS: Record<string, string> = {
  category_id: '分类',
  manufacturer_id: '制造商',
  package: '封装',
  status: '状态',
}

const FIELD_ORDER = ['category_id', 'manufacturer_id', 'package', 'status']

function itemChanges(item: BulkEditItemView): { field: string; label: string; before: string; after: string }[] {
  const fields = new Set([...Object.keys(item.before), ...Object.keys(item.after)])
  return FIELD_ORDER.filter((field) => fields.has(field)).map((field) => ({
    field,
    label: FIELD_LABELS[field] ?? field,
    before: valueLabel(field, item.before[field]),
    after: valueLabel(field, item.after[field]),
  }))
}

function itemErrorLabel(code: string): string {
  return BULK_ERROR_LABELS[code] ?? code
}

const previewSummary = computed(() => {
  if (!preview.value) return []
  const changes = buildChanges(false)
  if (!changes) return []
  const lines: string[] = []
  if ('category_id' in changes) lines.push(`分类 → ${categoryLabel(changes.category_id)}`)
  if ('manufacturer_id' in changes) {
    lines.push(`制造商 → ${changes.manufacturer_id ? manufacturerLabel(changes.manufacturer_id) : '清空'}`)
  }
  if ('package' in changes) lines.push(`封装 → ${changes.package ? changes.package : '清空'}`)
  if ('status' in changes) lines.push(`状态 → ${valueLabel('status', changes.status)}`)
  return lines
})

function buildChanges(showWarning = true): BulkEditChanges | null {
  const changes: BulkEditChanges = {}
  if (changesForm.enableCategory) {
    if (!changesForm.categoryId) {
      if (showWarning) message.warning('请选择要批量设置的新分类')
      return null
    }
    changes.category_id = changesForm.categoryId
  }
  if (changesForm.enableManufacturer) {
    changes.manufacturer_id = changesForm.manufacturerId ?? null
  }
  if (changesForm.enablePackage) {
    changes.package = changesForm.package.trim() || null
  }
  if (changesForm.enableStatus) {
    changes.status = changesForm.status
  }
  if (!Object.keys(changes).length) {
    if (showWarning) message.warning('请至少勾选一个要修改的字段')
    return null
  }
  return changes
}

function buildRequest(): BulkEditRequest | null {
  if (!targets.value.length) {
    message.warning('没有待批量编辑的物料')
    return null
  }
  const changes = buildChanges()
  if (!changes) return null
  return {
    items: targets.value.map((item) => ({ part_id: item.part_id, revision: item.revision })),
    changes,
  }
}

async function runPreview(): Promise<void> {
  previewError.value = null
  commitError.value = null
  commitResult.value = null
  const payload = buildRequest()
  if (!payload) return
  previewing.value = true
  try {
    preview.value = await partsApi.bulkPreview(payload)
  } catch (err) {
    previewError.value = err
    preview.value = null
  } finally {
    previewing.value = false
  }
}

async function runCommit(): Promise<void> {
  commitError.value = null
  if (!preview.value) return
  if (preview.value.invalid_count > 0) {
    message.warning('存在不可应用的条目，请先移除无效项或调整后再提交')
    return
  }
  const payload = buildRequest()
  if (!payload) return
  committing.value = true
  try {
    const result = await partsApi.bulkCommit(payload)
    commitResult.value = result
    preview.value = result
    message.success(`已应用 ${result.applied_count} 项修改`)
    committed.value = true
    bulk.clear()
    targets.value = []
  } catch (err) {
    commitError.value = err
  } finally {
    committing.value = false
  }
}

async function removeInvalidItems(): Promise<void> {
  if (!preview.value) return
  const invalidIds = new Set(
    preview.value.items.filter((item) => !item.can_apply).map((item) => item.part_id),
  )
  const remaining = targets.value.filter((item) => !invalidIds.has(item.part_id))
  if (!remaining.length) {
    message.warning('所有选中项都不可应用，请返回物料列表重新选择')
    targets.value = []
    bulk.clear()
    preview.value = null
    return
  }
  targets.value = remaining
  bulk.setTargets(remaining)
  await runPreview()
}

async function loadReference(): Promise<void> {
  const [categoryResult, manufacturerResult] = await Promise.allSettled([
    categoriesApi.list(),
    directoryApi.listManufacturers({ page: 1, page_size: 100, sort: 'name' }),
  ])
  if (categoryResult.status === 'fulfilled') categories.value = categoryResult.value
  if (manufacturerResult.status === 'fulfilled') manufacturers.value = manufacturerResult.value.items
}

function backToParts(): void {
  void router.push({ name: 'parts' })
}

onMounted(() => {
  void loadReference()
})
</script>

<template>
  <div>
    <PageHeader
      title="批量编辑物料"
      subtitle="先预览每一项修改前后的差异与错误，再提交。提交时会校验所选项的 revision。"
    >
      <template #extra>
        <NButton @click="backToParts">返回物料列表</NButton>
      </template>
    </PageHeader>

    <div v-if="!targets.length && !commitResult" class="ps-card">
      <NAlert type="info" :bordered="false" title="尚未选择物料">
        请先返回物料列表，在当前页勾选要修改的物料，然后点击“批量编辑所选”。
      </NAlert>
      <div class="ps-actions" style="margin-top: 12px">
        <NButton type="primary" @click="backToParts">去物料列表选择</NButton>
      </div>
    </div>

    <div v-else class="ps-stack">
      <div v-if="commitResult" class="ps-card">
        <NAlert type="success" :bordered="false" title="批量编辑已提交">
          成功应用 {{ commitResult.applied_count }} 项；共 {{ commitResult.items.length }} 项，
          无效 {{ commitResult.invalid_count }} 项。
        </NAlert>
        <div class="ps-actions" style="margin-top: 12px">
          <NButton type="primary" @click="backToParts">返回物料列表</NButton>
        </div>
      </div>

      <div v-if="targets.length" class="ps-card">
        <div class="ps-section-title">
          <span>已选物料（{{ targets.length }} 项）</span>
          <span class="ps-muted">仅当前物料列表页勾选的物料会带入</span>
        </div>
        <div class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>内部编号</th>
                <th>名称</th>
                <th>revision</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in targets" :key="item.part_id">
                <td class="ps-mono">{{ item.internal_code }}</td>
                <td>{{ item.name }}</td>
                <td class="ps-mono">{{ item.revision }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-if="targets.length" class="ps-card">
        <div class="ps-section-title">
          <span>要修改的字段</span>
          <span class="ps-muted">只提交已勾选的字段</span>
        </div>
        <div class="ps-stack" style="gap: 12px">
          <div class="ps-row">
            <NCheckbox v-model:checked="changesForm.enableCategory">设置分类</NCheckbox>
            <div style="min-width: 240px; flex: 1; max-width: 420px">
              <CategoryTreeSelect
                v-if="changesForm.enableCategory"
                v-model="changesForm.categoryId"
                placeholder="选择目标分类"
                :clearable="false"
              />
            </div>
            <span class="ps-muted">已有参数值或目标分类含必填参数时可能无法批量修改</span>
          </div>
          <div class="ps-row">
            <NCheckbox v-model:checked="changesForm.enableManufacturer">设置制造商</NCheckbox>
            <div style="min-width: 240px; flex: 1; max-width: 420px">
              <NSelect
                v-if="changesForm.enableManufacturer"
                v-model:value="changesForm.manufacturerId"
                :options="manufacturerOptions"
                placeholder="留空表示清空制造商"
                clearable
                filterable
              />
            </div>
            <span class="ps-muted">留空并勾选即清空制造商</span>
          </div>
          <div class="ps-row">
            <NCheckbox v-model:checked="changesForm.enablePackage">设置封装</NCheckbox>
            <div style="min-width: 240px; flex: 1; max-width: 420px">
              <NInput
                v-if="changesForm.enablePackage"
                v-model:value="changesForm.package"
                placeholder="留空表示清空封装"
              />
            </div>
            <span class="ps-muted">留空并勾选即清空封装</span>
          </div>
          <div class="ps-row">
            <NCheckbox v-model:checked="changesForm.enableStatus">设置状态</NCheckbox>
            <div style="width: 180px">
              <NSelect
                v-if="changesForm.enableStatus"
                v-model:value="changesForm.status"
                :options="statusOptions"
              />
            </div>
            <span class="ps-muted">不能在此恢复已归档物料</span>
          </div>
        </div>
        <div class="ps-actions" style="margin-top: 14px">
          <NButton type="primary" :loading="previewing" @click="runPreview">预览修改</NButton>
        </div>
      </div>

      <ErrorAlert :error="previewError" title="预览失败" />
      <ErrorAlert :error="commitError" title="提交失败" />

      <div v-if="preview" class="ps-card">
        <div class="ps-section-title">
          <span>预览结果</span>
          <span class="ps-muted">
            有效 {{ preview.valid_count }} 项 · 无效 {{ preview.invalid_count }} 项
          </span>
        </div>
        <NAlert
          v-if="preview.invalid_count > 0"
          type="warning"
          :bordered="false"
          title="存在无法应用的条目"
          style="margin-bottom: 10px"
        >
          后端要求所有选中项均可应用才会执行批量提交。请移除无效项并重新预览，或返回列表重新选择。
          <div v-if="targets.length && !commitResult" class="ps-actions" style="margin-top: 8px">
            <NButton size="small" @click="removeInvalidItems">移除无效项并重新预览</NButton>
          </div>
        </NAlert>
        <div v-if="previewSummary.length" class="ps-row" style="margin-bottom: 10px">
          <span class="ps-muted">修改内容：</span>
          <span v-for="line in previewSummary" :key="line" class="ps-hint-box">{{ line }}</span>
        </div>
        <div class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>物料</th>
                <th>可应用</th>
                <th>修改前 → 修改后</th>
                <th>错误</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in preview.items" :key="item.part_id">
                <td>
                  <div class="ps-mono">{{ item.internal_code }}</div>
                  <div class="ps-muted">{{ item.name }}</div>
                </td>
                <td>
                  <NTag v-if="item.can_apply" type="success" size="small" :bordered="false">可应用</NTag>
                  <NTag v-else type="error" size="small" :bordered="false">不可应用</NTag>
                </td>
                <td>
                  <div v-if="!itemChanges(item).length" class="ps-muted">无变化</div>
                  <div v-for="change in itemChanges(item)" :key="change.field">
                    <span class="ps-muted">{{ change.label }}：</span>
                    {{ change.before }}
                    <span class="ps-muted"> → </span>
                    <strong>{{ change.after }}</strong>
                  </div>
                </td>
                <td>
                  <div v-if="!item.errors.length" class="ps-muted">—</div>
                  <div v-for="code in item.errors" :key="code" style="color: var(--ps-danger)">
                    {{ itemErrorLabel(code) }}
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="targets.length && !commitResult" class="ps-actions" style="margin-top: 12px">
          <NButton
            type="primary"
            :loading="committing"
            :disabled="preview.invalid_count > 0 || preview.valid_count === 0"
            @click="runCommit"
          >
            应用批量修改（{{ preview.valid_count }} 项）
          </NButton>
          <span class="ps-muted">提交时会再次校验 revision，若数据已变化将提示失败。</span>
        </div>
      </div>
    </div>
  </div>
</template>
