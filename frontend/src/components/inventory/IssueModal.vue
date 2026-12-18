<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, NSelect, useMessage } from 'naive-ui'

import { inventoryApi, projectsApi } from '@/api/endpoints'
import type {
  IssueRequest,
  ProjectDetail,
  ProjectView,
  StockItemView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { bomVersionStateLabel, formatQuantity } from '@/utils/format'
import { IdempotentRequest } from '@/utils/idempotency'

const props = defineProps<{ show: boolean; stockItem: StockItemView | null }>()
const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'done'): void
}>()

const message = useMessage()
const gate = new IdempotentRequest()
const error = ref<unknown>(null)
const submitting = ref(false)
const form = reactive({
  quantity: '',
  reason: '',
  project_id: null as string | null,
  bom_version_id: null as string | null,
})

const projects = ref<ProjectView[]>([])
const projectsLoading = ref(false)
const projectsError = ref<unknown>(null)
const projectDetail = ref<ProjectDetail | null>(null)
const projectLoading = ref(false)
const projectError = ref<unknown>(null)
let projectSequence = 0

const projectOptions = computed(() =>
  projects.value.map((project) => ({
    label: `${project.code} · ${project.name}`,
    value: project.id,
  })),
)

const versionOptions = computed(() => {
  const detail = projectDetail.value
  if (!detail || detail.id !== form.project_id) return []
  const options: { label: string; value: string }[] = []
  for (const bom of detail.boms) {
    for (const version of bom.versions) {
      options.push({
        label: `${bom.code} ${bom.name} · ${version.version}（${bomVersionStateLabel(version.state)}）`,
        value: version.id,
      })
    }
  }
  return options
})

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

function reset(): void {
  form.quantity = ''
  form.reason = ''
  form.project_id = null
  form.bom_version_id = null
  error.value = null
  projectDetail.value = null
  projectError.value = null
  projectsError.value = null
  gate.reset()
}

async function loadProjects(): Promise<void> {
  projectsLoading.value = true
  projectsError.value = null
  try {
    const page = await projectsApi.list({
      status: 'active',
      page: 1,
      page_size: 100,
      sort: 'code',
    })
    projects.value = page.items
  } catch (err) {
    projects.value = []
    projectsError.value = err
  } finally {
    projectsLoading.value = false
  }
}

async function loadProjectDetail(projectId: string): Promise<void> {
  const sequence = ++projectSequence
  projectLoading.value = true
  projectError.value = null
  try {
    const detail = await projectsApi.get(projectId)
    if (sequence !== projectSequence) return
    projectDetail.value = detail
  } catch (err) {
    if (sequence !== projectSequence) return
    projectDetail.value = null
    projectError.value = err
  } finally {
    if (sequence === projectSequence) projectLoading.value = false
  }
}

watch(
  () => form.project_id,
  (projectId) => {
    form.bom_version_id = null
    projectDetail.value = null
    projectError.value = null
    if (!projectId) {
      projectSequence += 1
      projectLoading.value = false
      return
    }
    void loadProjectDetail(projectId)
  },
)

watch(
  () => [props.show, props.stockItem?.id] as const,
  ([show]) => {
    if (show) {
      reset()
      void loadProjects()
    }
  },
)

async function submit(): Promise<void> {
  error.value = null
  const item = props.stockItem
  if (!item) return
  if (!form.quantity.trim()) {
    message.warning('请填写出库数量')
    return
  }
  const payload: IssueRequest = {
    stock_item_id: item.id,
    quantity: form.quantity.trim(),
    reason: form.reason.trim() || null,
    project_id: form.project_id ?? null,
    bom_version_id: form.project_id ? (form.bom_version_id ?? null) : null,
  }
  submitting.value = true
  try {
    const response = await inventoryApi.issue(payload, gate.keyFor(payload))
    message.success(
      `已出库，当前结存 ${formatQuantity(response.stock_item.quantity, response.stock_item.base_unit)}（revision ${response.stock_item.revision}）`,
    )
    gate.reset()
    visible.value = false
    emit('done')
  } catch (err) {
    error.value = err
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <NModal
    v-model:show="visible"
    preset="card"
    title="手工出库"
    :style="{ width: 'min(560px, calc(100vw - 24px))' }"
    :mask-closable="!submitting"
  >
    <div v-if="stockItem" class="ps-stack" data-testid="issue-modal" style="gap: 12px">
      <dl class="ps-kv">
        <dt>物料</dt>
        <dd>{{ stockItem.part_internal_code }} · {{ stockItem.part_name }}</dd>
        <dt>批次 / 库位</dt>
        <dd>
          {{ stockItem.lot_code }} ·
          {{ stockItem.location_code }} {{ stockItem.location_name }}
          <StatusTag kind="availability" :value="stockItem.location_availability" />
        </dd>
        <dt>当前结存</dt>
        <dd>
          <strong>{{ formatQuantity(stockItem.quantity, stockItem.base_unit) }}</strong>
          <span class="ps-muted"> · revision {{ stockItem.revision }}</span>
        </dd>
      </dl>
      <div class="ps-hint-box">
        出库会校验结存，不允许负库存；隔离库位的库存同样按批次/库位扣减。数量以十进制字符串提交。
      </div>
      <ErrorAlert :error="error" title="出库失败" />
      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label" for="issue-qty">出库数量（必填）</label>
          <NInput :input-props="{ id: 'issue-qty' }" v-model:value="form.quantity" :placeholder="`不超过 ${stockItem.quantity} ${stockItem.base_unit}`" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label" for="issue-reason">原因（可选）</label>
          <NInput :input-props="{ id: 'issue-reason' }" v-model:value="form.reason" placeholder="例如 项目领用、报废" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">关联项目（可选）</label>
          <NSelect
            data-testid="issue-project-select"
            v-model:value="form.project_id"
            :options="projectOptions"
            :loading="projectsLoading"
            placeholder="不关联项目"
            clearable
            filterable
          />
          <span v-if="projectsError" class="ps-muted" style="color: var(--ps-danger)">
            项目选项加载失败，可不关联项目继续出库
          </span>
        </div>
        <div class="ps-field">
          <label class="ps-field-label">BOM 版本（可选，需先选择项目）</label>
          <NSelect
            data-testid="issue-bom-select"
            v-model:value="form.bom_version_id"
            :options="versionOptions"
            :loading="projectLoading"
            :disabled="!form.project_id"
            placeholder="不关联 BOM 版本"
            clearable
            filterable
          />
          <span v-if="projectError" class="ps-muted" style="color: var(--ps-danger)">
            项目 BOM 版本加载失败，当前只能关联项目
          </span>
        </div>
      </div>
      <div class="ps-hint-box">
        项目与 BOM 版本均为可选。选择 BOM 版本时只能从所选项目的 BOM 版本中选择，服务端会再次校验归属；只关联项目也可以出库。
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="submitting" @click="visible = false">取消</NButton>
        <NButton type="primary" :loading="submitting" @click="submit">确认出库</NButton>
      </div>
    </div>
  </NModal>
</template>
