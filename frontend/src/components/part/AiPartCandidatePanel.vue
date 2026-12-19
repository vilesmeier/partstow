<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { NAlert, NButton, NInput, NSelect, NSpin, NTag } from 'naive-ui'

import { aiApi, attachmentsApi } from '@/api/endpoints'
import type {
  AiFieldDiff,
  AiJobDetail,
  AiPublicInfo,
  AiPartCandidateResult,
  AiParameterPreview,
  AttachmentView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'

const props = withDefaults(
  defineProps<{
    partId?: string | null
    categoryId?: string | null
    initialMpn?: string
    initialSupplierSku?: string
    initialDescription?: string
  }>(),
  {
    partId: null,
    categoryId: null,
    initialMpn: '',
    initialSupplierSku: '',
    initialDescription: '',
  },
)

const emit = defineEmits<{
  (
    event: 'apply',
    payload: {
      jobId: string
      result: AiPartCandidateResult
      fields: string[]
      parameterKeys: string[]
    },
  ): void
}>()

const form = reactive({
  mpn: props.initialMpn,
  supplier_sku: props.initialSupplierSku,
  description: props.initialDescription,
  datasheet_attachment_id: null as string | null,
  instructions: '',
  confirmSend: false,
})
const attachments = ref<AttachmentView[]>([])
const aiInfo = ref<AiPublicInfo | null>(null)
const submitting = ref(false)
const error = ref<unknown>(null)
const job = ref<AiJobDetail | null>(null)
const selectedFields = ref<string[]>([])
const selectedParams = ref<string[]>([])
const polling = ref(false)
let pollTimer: ReturnType<typeof setTimeout> | undefined

const result = computed<AiPartCandidateResult | null>(() => {
  const value = job.value?.result
  return value ? (value as unknown as AiPartCandidateResult) : null
})

const pdfOptions = computed(() =>
  attachments.value
    .filter((item) => item.kind === 'file' && (item.mime === 'application/pdf' || item.filename?.toLowerCase().endsWith('.pdf')))
    .map((item) => ({ label: `${item.title}${item.filename ? ` · ${item.filename}` : ''}`, value: item.id })),
)

const hasInput = computed(
  () => Boolean(form.mpn.trim() || form.supplier_sku.trim() || form.description.trim() || form.datasheet_attachment_id),
)

function clearPoll(): void {
  if (pollTimer) clearTimeout(pollTimer)
  pollTimer = undefined
  polling.value = false
}

async function poll(jobId: string): Promise<void> {
  polling.value = true
  try {
    const detail = await aiApi.job(jobId)
    job.value = detail
    if (detail.status === 'queued' || detail.status === 'running') {
      pollTimer = setTimeout(() => void poll(jobId), 1000)
      return
    }
    clearPoll()
    if (detail.status === 'failed') {
      error.value = null
      return
    }
    selectedFields.value = (result.value?.fields ?? [])
      .filter((item) => item.candidate_value !== null && item.candidate_value !== undefined)
      .map((item) => item.field)
    selectedParams.value = (result.value?.parameters ?? [])
      .filter((item) => item.matched && item.definition_id && item.value !== null && item.value !== undefined)
      .map((item) => item.key)
  } catch (err) {
    clearPoll()
    error.value = err
  }
}

async function submit(): Promise<void> {
  if (!form.confirmSend) {
    error.value = new Error('请先确认可以将所选数据发送到管理员配置的 AI Provider')
    return
  }
  if (!hasInput.value) {
    error.value = new Error('请至少填写 MPN、供应商 SKU、描述或选择 Datasheet')
    return
  }
  submitting.value = true
  error.value = null
  job.value = null
  clearPoll()
  try {
    const created = await aiApi.createPartCandidate({
      mpn: form.mpn.trim() || null,
      supplier_sku: form.supplier_sku.trim() || null,
      description: form.description.trim() || null,
      datasheet_attachment_id: form.datasheet_attachment_id,
      part_id: props.partId,
      category_id: props.categoryId,
      instructions: form.instructions.trim() || null,
      confirm_send: true,
    })
    job.value = { ...created, request_id: null, result: null }
    await poll(created.id)
  } catch (err) {
    error.value = err
  } finally {
    submitting.value = false
  }
}

function toggleField(field: string): void {
  selectedFields.value = selectedFields.value.includes(field)
    ? selectedFields.value.filter((item) => item !== field)
    : [...selectedFields.value, field]
}

function toggleParam(key: string): void {
  selectedParams.value = selectedParams.value.includes(key)
    ? selectedParams.value.filter((item) => item !== key)
    : [...selectedParams.value, key]
}

function applySelected(): void {
  if (!result.value || !job.value) return
  if (!selectedFields.value.length && !selectedParams.value.length) {
    error.value = new Error('请选择要填入表单的字段或参数')
    return
  }
  emit('apply', {
    jobId: job.value.id,
    result: result.value,
    fields: [...selectedFields.value],
    parameterKeys: [...selectedParams.value],
  })
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (Array.isArray(value)) return value.join(', ')
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function inputValue(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (Array.isArray(value)) return value.join(', ')
  return String(value)
}

function statusLabel(status: string): string {
  return (
    {
      new: '新增',
      changed: '有差异',
      same: '相同',
      unchanged: '保持本地',
      missing: '缺失',
    }[status] ?? status
  )
}

function statusType(status: string): 'success' | 'warning' | 'info' | 'default' {
  if (status === 'same') return 'success'
  if (status === 'changed') return 'warning'
  if (status === 'new') return 'info'
  return 'default'
}

function fieldSelected(field: AiFieldDiff): boolean {
  return selectedFields.value.includes(field.field)
}

function paramSelected(param: AiParameterPreview): boolean {
  return selectedParams.value.includes(param.key)
}

onMounted(async () => {
  try {
    aiInfo.value = await aiApi.info()
  } catch {
    aiInfo.value = null
  }
  if (props.partId) {
    try {
      attachments.value = await attachmentsApi.list(props.partId)
    } catch {
      attachments.value = []
    }
  }
})

onBeforeUnmount(clearPoll)
</script>

<template>
  <div class="ps-card">
    <div class="ps-section-title">
      <span>AI 智能建档（可选）</span>
      <NTag size="small" :bordered="false">人工确认后写入</NTag>
    </div>
    <div class="ps-muted" style="margin-bottom: 10px">
      将向管理员配置的外部 AI Provider 发送下列 MPN、供应商 SKU、描述、备注、所选 Datasheet 文本以及本地分类/参数定义用于字段映射。
      结果只作为候选，不会自动创建或修改物料、分类、制造商或参数模板。
      <div v-if="aiInfo" style="margin-top: 4px">数据处理策略：{{ aiInfo.data_policy }}</div>
      <div v-if="aiInfo && !aiInfo.available" style="margin-top: 4px">当前 AI 服务未配置或未启用，提交会返回明确错误，不影响手工建档。</div>
    </div>
    <ErrorAlert :error="error" title="AI 智能建档失败" />
    <div class="ps-form-grid">
      <div class="ps-field">
        <label class="ps-field-label">MPN</label>
        <NInput v-model:value="form.mpn" placeholder="例如 RC0603FR-0710KL" />
      </div>
      <div class="ps-field">
        <label class="ps-field-label">供应商 SKU（可选）</label>
        <NInput v-model:value="form.supplier_sku" placeholder="供应商 SKU" />
      </div>
      <div class="ps-field ps-span-2">
        <label class="ps-field-label">描述 / 目标（可选）</label>
        <NInput
          v-model:value="form.description"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 5 }"
          placeholder="例如：1200 V SiC MOSFET，TO-247 封装"
        />
      </div>
      <div v-if="props.partId" class="ps-field">
        <label class="ps-field-label">Datasheet 附件（可选，仅 PDF）</label>
        <NSelect
          v-model:value="form.datasheet_attachment_id"
          :options="pdfOptions"
          placeholder="不附加 Datasheet"
          clearable
        />
      </div>
      <div class="ps-field" :class="{ 'ps-span-2': !props.partId }">
        <label class="ps-field-label">补充指令（可选）</label>
        <NInput v-model:value="form.instructions" placeholder="例如：优先使用已有参数定义" />
      </div>
    </div>
    <div class="ps-row" style="margin-top: 8px">
      <label class="ps-scope-option" style="max-width: 100%">
        <input v-model="form.confirmSend" class="ps-checkbox" type="checkbox">
        <span>我已知晓上述数据会发送到管理员配置的外部 AI 服务，并同意生成候选。</span>
      </label>
    </div>
    <div class="ps-actions" style="margin-top: 10px">
      <NButton type="primary" :loading="submitting || polling" :disabled="!form.confirmSend" @click="submit">
        生成 AI 候选
      </NButton>
      <span v-if="job" class="ps-muted">
        任务 {{ job.id }} · {{ job.status === 'completed' ? '已完成' : job.status === 'failed' ? '失败' : '处理中' }}
      </span>
    </div>
    <NAlert v-if="job?.status === 'failed'" type="error" :bordered="false" style="margin-top: 10px">
      {{ job.error_code ?? 'AI 任务失败' }}：{{ job.error_message ?? '请稍后重试或检查 AI 配置' }}
    </NAlert>
    <div v-if="polling" class="ps-row" style="margin-top: 10px"><NSpin size="small" /> 正在生成候选…</div>

    <template v-if="result">
      <div style="margin-top: 14px" class="ps-stack">
        <NAlert v-if="result.warnings.length" type="warning" :bordered="false">
          {{ result.warnings.join('；') }}
        </NAlert>
        <NAlert v-if="result.missing_fields.length" type="warning" :bordered="false">
          创建前仍需填写：{{ result.missing_fields.join('、') }}
        </NAlert>
        <NAlert v-if="result.duplicates.length" type="warning" :bordered="false">
          发现 {{ result.duplicates.length }} 个可能的重复候选：
          <span v-for="item in result.duplicates" :key="item.id" style="margin-right: 8px">
            {{ item.internal_code }} / {{ item.mpn ?? '无 MPN' }}（{{ item.manufacturer_name ?? '无制造商' }}）
          </span>
          。请确认不会重复建档。
        </NAlert>
        <div>
          <div class="ps-section-title">字段差异（本地值 vs 候选值）</div>
          <div class="ps-table-wrap">
            <table class="ps-table">
              <thead><tr><th>选择</th><th>字段</th><th>本地值</th><th>候选值</th><th>来源</th><th>差异</th></tr></thead>
              <tbody>
                <tr v-for="field in result.fields" :key="field.field">
                  <td>
                    <input
                      class="ps-checkbox"
                      type="checkbox"
                      :disabled="field.candidate_value === null || field.candidate_value === undefined"
                      :checked="fieldSelected(field)"
                      @change="toggleField(field.field)"
                    >
                  </td>
                  <td>{{ field.label }}<div class="ps-muted ps-mono">{{ field.field }}</div></td>
                  <td class="ps-wrap">{{ displayValue(field.local_value) }}</td>
                  <td class="ps-wrap">{{ displayValue(field.candidate_value) }}</td>
                  <td class="ps-wrap">{{ field.source }}</td>
                  <td>
                    <NTag size="small" :bordered="false" :type="statusType(field.status)">{{ statusLabel(field.status) }}</NTag>
                    <div v-if="field.note" class="ps-muted">{{ field.note }}</div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="result.category_name" class="ps-muted" style="margin-top: 4px">
            分类候选：{{ result.category_name }}（{{ result.category_id }}）。
          </div>
          <div v-if="result.manufacturer_name" class="ps-muted">
            制造商候选：{{ result.manufacturer_name }}<template v-if="!result.manufacturer_id">（本地目录无匹配，不会自动创建）</template>
          </div>
        </div>
        <div>
          <div class="ps-section-title">参数候选（仅匹配到现有定义的项目可应用）</div>
          <div v-if="result.parameters.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead><tr><th>选择</th><th>参数</th><th>候选值</th><th>来源 / 证据</th><th>状态</th></tr></thead>
              <tbody>
                <tr v-for="param in result.parameters" :key="param.key">
                  <td>
                    <input
                      class="ps-checkbox"
                      type="checkbox"
                      :disabled="!param.matched || !param.definition_id || param.value === null || param.value === undefined"
                      :checked="paramSelected(param)"
                      @change="toggleParam(param.key)"
                    >
                  </td>
                  <td>{{ param.label }}<div class="ps-muted ps-mono">{{ param.key }}</div></td>
                  <td class="ps-wrap">
                    {{ displayValue(param.value) }} {{ param.unit ?? '' }}
                    <div v-if="param.raw_value !== null && param.raw_value !== param.value" class="ps-muted">
                      原始：{{ displayValue(param.raw_value) }} {{ param.raw_unit ?? '' }}
                    </div>
                  </td>
                  <td class="ps-wrap">
                    {{ param.source }}
                    <div v-if="param.evidence" class="ps-muted">{{ param.evidence }}</div>
                    <div v-if="param.warning" class="ps-muted">{{ param.warning }}</div>
                  </td>
                  <td>
                    <NTag size="small" :bordered="false" :type="param.matched ? 'success' : 'warning'">
                      {{ param.matched ? '已映射' : '未映射（不会应用）' }}
                    </NTag>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ps-muted">AI 没有返回参数候选。</div>
        </div>
        <div class="ps-actions">
          <NButton type="primary" @click="applySelected">将所选字段和参数填入表单</NButton>
          <span class="ps-muted">提交保存时会把来源任务 ID 和已应用字段记录到物料来源记录。</span>
        </div>
      </div>
    </template>
  </div>
</template>
