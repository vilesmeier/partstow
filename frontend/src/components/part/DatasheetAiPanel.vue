<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { NAlert, NButton, NInput, NSelect, NSpin, NTag, useMessage } from 'naive-ui'

import { aiApi, attachmentsApi } from '@/api/endpoints'
import type {
  AiExtractionCandidateUpdate,
  AiExtractionCandidateView,
  AiJobDetail,
  AiPublicInfo,
  AttachmentView,
  PartDetail,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'

const props = defineProps<{
  partId: string
  revision: number
}>()

const emit = defineEmits<{ (event: 'applied', part: PartDetail): void }>()

const message = useMessage()
const attachments = ref<AttachmentView[]>([])
const aiInfo = ref<AiPublicInfo | null>(null)
const selectedAttachment = ref<string | null>(null)
const instructions = ref('')
const confirmSend = ref(false)
const loading = ref(false)
const error = ref<unknown>(null)
const parsing = ref(false)
const job = ref<AiJobDetail | null>(null)
const candidates = ref<AiExtractionCandidateView[]>([])
const pollTimer = ref<ReturnType<typeof setTimeout> | undefined>(undefined)
const candidateError = ref<unknown>(null)
const applyError = ref<unknown>(null)
const applying = ref(false)
const selectedApply = ref<string[]>([])
const variantConfirmed = reactive<Record<string, boolean>>({})
const edits = reactive<
  Record<string, { value_kind: AiExtractionCandidateView['value_kind']; normalized_value: string; normalized_unit: string }>
>({})

const pdfOptions = computed(() =>
  attachments.value
    .filter((item) => item.kind === 'file' && (item.mime === 'application/pdf' || item.filename?.toLowerCase().endsWith('.pdf')))
    .map((item) => ({ label: `${item.title}${item.filename ? ` · ${item.filename}` : ''}`, value: item.id })),
)
const editable = computed(() => !['applied'].includes(job.value?.status ?? '') && candidates.value.some((item) => item.status !== 'applied'))

const canSubmit = computed(() => Boolean(selectedAttachment.value && confirmSend.value && !parsing.value))

const valueKindOptions = [
  { label: '单值', value: 'single' },
  { label: '最小值', value: 'min' },
  { label: '典型值', value: 'typ' },
  { label: '最大值', value: 'max' },
]

function qualificationLabel(value: string | null): string {
  return (
    {
      absolute_maximum: '绝对最大值',
      recommended: '推荐工作条件',
      electrical: '电气特性',
      typical: '典型值',
      unknown: '未说明',
    }[value ?? ''] ?? value ?? '未说明'
  )
}

function statusType(status: string): 'warning' | 'success' | 'error' | 'default' {
  if (status === 'approved') return 'success'
  if (status === 'rejected') return 'error'
  if (status === 'applied') return 'default'
  return 'warning'
}

function statusLabel(status: string): string {
  return { pending: '待确认', approved: '已确认', rejected: '已拒绝', applied: '已应用' }[status] ?? status
}

function resetEdits(): void {
  for (const key of Object.keys(edits)) delete edits[key]
  for (const key of Object.keys(variantConfirmed)) delete variantConfirmed[key]
  for (const candidate of candidates.value) {
    edits[candidate.id] = {
      value_kind: candidate.value_kind,
      normalized_value: candidate.normalized_value ?? '',
      normalized_unit: candidate.normalized_unit ?? '',
    }
    variantConfirmed[candidate.id] = false
  }
}

async function loadCandidates(jobId: string): Promise<void> {
  candidateError.value = null
  const page = await aiApi.extractions({ job_id: jobId, page: 1, page_size: 100 })
  candidates.value = page.items
  resetEdits()
  selectedApply.value = page.items
    .filter((item) => item.status === 'approved' && !item.variant_conflict)
    .map((item) => item.id)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    attachments.value = await attachmentsApi.list(props.partId)
    if (!selectedAttachment.value) {
      selectedAttachment.value = pdfOptions.value[0]?.value ?? null
    }
  } catch (err) {
    error.value = err
  } finally {
    loading.value = false
  }
}

function clearPoll(): void {
  if (pollTimer.value) clearTimeout(pollTimer.value)
  pollTimer.value = undefined
}

async function poll(jobId: string): Promise<void> {
  try {
    const detail = await aiApi.job(jobId)
    job.value = detail
    if (detail.status === 'queued' || detail.status === 'running') {
      pollTimer.value = setTimeout(() => void poll(jobId), 1000)
      return
    }
    if (detail.status === 'completed') {
      await loadCandidates(jobId)
    }
    parsing.value = false
  } catch (err) {
    parsing.value = false
    error.value = err
  }
}

async function parse(): Promise<void> {
  if (!selectedAttachment.value) return
  if (!confirmSend.value) {
    message.warning('请先确认可以将所选 Datasheet 文本发送到 AI Provider')
    return
  }
  parsing.value = true
  error.value = null
  applyError.value = null
  candidates.value = []
  clearPoll()
  try {
    const created = await aiApi.parseDatasheet({
      part_id: props.partId,
      attachment_id: selectedAttachment.value,
      instructions: instructions.value.trim() || null,
      confirm_send: true,
    })
    job.value = { ...created, request_id: null, result: null }
    await poll(created.id)
  } catch (err) {
    error.value = err
    parsing.value = false
  }
}

function setStatus(candidate: AiExtractionCandidateView, status: 'approved' | 'rejected' | 'pending'): void {
  const payload: AiExtractionCandidateUpdate = { status }
  if (status === 'approved' && candidate.variant_conflict) {
    payload.variant_confirmed = variantConfirmed[candidate.id] === true
  }
  if (edits[candidate.id]) {
    // The edit fields are saved by their own button; approval only changes status.
  }
  void updateCandidate(candidate.id, payload)
}

async function saveValue(candidate: AiExtractionCandidateView): Promise<void> {
  const edit = edits[candidate.id]
  if (!edit) return
  await updateCandidate(candidate.id, {
    normalized_value: edit.normalized_value.trim() || null,
    normalized_unit: edit.normalized_unit.trim() || null,
  })
}

async function recompute(candidate: AiExtractionCandidateView): Promise<void> {
  const edit = edits[candidate.id]
  if (!edit) return
  candidateError.value = null
  try {
    const updated = await aiApi.updateExtraction(candidate.id, { value_kind: edit.value_kind })
    message.success('已按所选值类型重新规范化')
    const index = candidates.value.findIndex((item) => item.id === candidate.id)
    if (index >= 0) candidates.value[index] = updated
    edits[candidate.id] = {
      value_kind: updated.value_kind,
      normalized_value: updated.normalized_value ?? '',
      normalized_unit: updated.normalized_unit ?? '',
    }
  } catch (err) {
    candidateError.value = err
  }
}

async function updateCandidate(
  candidateId: string,
  payload: AiExtractionCandidateUpdate,
): Promise<void> {
  candidateError.value = null
  try {
    const updated = await aiApi.updateExtraction(candidateId, payload)
    const index = candidates.value.findIndex((item) => item.id === candidateId)
    if (index >= 0) candidates.value[index] = updated
    edits[candidateId] = {
      value_kind: updated.value_kind,
      normalized_value: updated.normalized_value ?? '',
      normalized_unit: updated.normalized_unit ?? '',
    }
    if (updated.status === 'approved' && !updated.variant_conflict) {
      if (!selectedApply.value.includes(candidateId)) {
        selectedApply.value = [...selectedApply.value, candidateId]
      }
    } else {
      selectedApply.value = selectedApply.value.filter((id) => id !== candidateId)
    }
  } catch (err) {
    candidateError.value = err
  }
}

function toggleApply(candidateId: string, checked: boolean): void {
  selectedApply.value = checked
    ? [...new Set([...selectedApply.value, candidateId])]
    : selectedApply.value.filter((id) => id !== candidateId)
}

async function apply(): Promise<void> {
  const ids = selectedApply.value.filter((id) => {
    const candidate = candidates.value.find((item) => item.id === id)
    return candidate?.status === 'approved' && !candidate.variant_conflict
  })
  if (!ids.length) {
    message.warning('请先确认并选择至少一个待应用参数')
    return
  }
  applying.value = true
  applyError.value = null
  try {
    const part = await aiApi.applyExtractions({
      part_id: props.partId,
      candidate_ids: ids,
      revision: props.revision,
    })
    message.success('已应用所选参数，并记录 AI 来源')
    emit('applied', part)
    if (job.value) await loadCandidates(job.value.id)
  } catch (err) {
    applyError.value = err
  } finally {
    applying.value = false
  }
}

async function loadInfo(): Promise<void> {
  try {
    aiInfo.value = await aiApi.info()
  } catch {
    aiInfo.value = null
  }
}

onMounted(() => {
  void load()
  void loadInfo()
})
onBeforeUnmount(clearPoll)
</script>

<template>
  <div class="ps-card">
    <div class="ps-section-title">
      <span>AI Datasheet 解析</span>
      <NTag size="small" :bordered="false">人工确认后应用</NTag>
    </div>
    <div class="ps-muted" style="margin-bottom: 10px">
      仅解析已上传 PDF 的文本层；OCR/视觉能力当前未启用。发送前请确认所选 Datasheet 文本会传送到管理员配置的外部 AI Provider。
      解析结果只作为待审核候选，不会自动写入物料参数。
      <div v-if="aiInfo" style="margin-top: 4px">数据处理策略：{{ aiInfo.data_policy }}</div>
      <div v-if="aiInfo && !aiInfo.available" style="margin-top: 4px">当前 AI 服务未配置或未启用，提交会返回明确错误。</div>
    </div>
    <ErrorAlert :error="error" title="Datasheet 解析失败" />
    <div class="ps-form-grid">
      <div class="ps-field">
        <label class="ps-field-label">PDF 附件</label>
        <NSelect
          v-model:value="selectedAttachment"
          :options="pdfOptions"
          placeholder="选择 PDF"
          :disabled="!pdfOptions.length || parsing"
        />
        <span v-if="!loading && !pdfOptions.length" class="ps-muted">该物料尚无上传的 PDF 附件。</span>
      </div>
      <div class="ps-field">
        <label class="ps-field-label">补充指令（可选）</label>
        <NInput v-model:value="instructions" placeholder="例如：只提取电气特性表中的参数" :disabled="parsing" />
      </div>
    </div>
    <label class="ps-scope-option" style="max-width: 100%; margin-top: 8px">
      <input v-model="confirmSend" class="ps-checkbox" type="checkbox">
      <span>我已知晓所选 Datasheet 文本将发送到外部 AI 服务，并同意生成待审核参数候选。</span>
    </label>
    <div class="ps-actions" style="margin-top: 10px">
      <NButton type="primary" :disabled="!canSubmit" :loading="parsing" @click="parse">
        解析 Datasheet
      </NButton>
      <span v-if="job" class="ps-muted">
        任务 {{ job.id }} · {{ job.status === 'completed' ? '已完成' : job.status === 'failed' ? '失败' : '处理中' }}
      </span>
    </div>
    <NAlert v-if="job?.status === 'failed'" type="error" :bordered="false" style="margin-top: 10px">
      {{ job.error_code ?? 'AI 任务失败' }}：{{ job.error_message ?? '请检查 AI 配置后重试' }}
    </NAlert>
    <div v-if="parsing && !job" class="ps-muted" style="margin-top: 8px"><NSpin size="small" /> 处理中…</div>

    <template v-if="candidates.length">
      <div style="margin-top: 14px" class="ps-stack">
        <NAlert v-if="candidates.some((item) => item.variant_conflict)" type="warning" :bordered="false">
          检测到多个器件变体或变体冲突参数，确认器件变体前不能批准/应用。
        </NAlert>
        <NAlert v-if="job?.result?.['warnings']" type="info" :bordered="false">
          {{ (job.result?.['warnings'] as string[] | undefined)?.join('；') }}
        </NAlert>
        <ErrorAlert :error="candidateError" title="参数审核失败" />
        <ErrorAlert :error="applyError" title="参数应用失败" />
        <div class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>应用</th><th>参数</th><th>原始值 / 条件</th><th>规范化值</th><th>值类型</th><th>来源证据</th><th>状态与操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="candidate in candidates" :key="candidate.id">
                <td>
                  <input
                    class="ps-checkbox"
                    type="checkbox"
                    :disabled="candidate.status !== 'approved' || candidate.variant_conflict"
                    :checked="selectedApply.includes(candidate.id)"
                    :aria-label="`选择应用 ${candidate.parameter_label}`"
                    @change="toggleApply(candidate.id, ($event.target as HTMLInputElement).checked)"
                  >
                </td>
                <td>
                  <strong>{{ candidate.parameter_label }}</strong>
                  <div class="ps-muted ps-mono">{{ candidate.parameter_key }}</div>
                  <div v-if="candidate.qualification" class="ps-muted">
                    {{ qualificationLabel(candidate.qualification) }} · {{ candidate.value_kind }}
                  </div>
                  <div v-if="candidate.conditions" class="ps-muted">条件：{{ candidate.conditions }}</div>
                  <div v-if="candidate.device_variant" class="ps-muted">变体：{{ candidate.device_variant }}</div>
                  <div v-if="candidate.variant_conflict" class="ps-muted" style="color: var(--ps-danger)">
                    变体冲突，需确认
                  </div>
                </td>
                <td class="ps-wrap">
                  <span v-if="candidate.min_value !== null">min {{ candidate.min_value }} {{ candidate.raw_unit ?? '' }}<br></span>
                  <span v-if="candidate.typ_value !== null">typ {{ candidate.typ_value }} {{ candidate.raw_unit ?? '' }}<br></span>
                  <span v-if="candidate.max_value !== null">max {{ candidate.max_value }} {{ candidate.raw_unit ?? '' }}<br></span>
                  <span v-if="candidate.raw_value !== null">{{ candidate.raw_value }} {{ candidate.raw_unit ?? '' }}</span>
                  <div v-if="candidate.qualification === 'typical' || candidate.value_kind === 'typ'" class="ps-muted">
                    典型/电气值不能视为保证限值。
                  </div>
                </td>
                <td>
                  <div v-if="edits[candidate.id]" class="ps-stack" style="gap: 4px; min-width: 130px">
                    <NInput
                      v-model:value="edits[candidate.id].normalized_value"
                      size="small"
                      placeholder="规范值"
                      :disabled="candidate.status === 'applied'"
                    />
                    <NInput
                      v-model:value="edits[candidate.id].normalized_unit"
                      size="small"
                      placeholder="单位"
                      :disabled="candidate.status === 'applied'"
                    />
                    <NButton
                      size="tiny"
                      :disabled="candidate.status === 'applied'"
                      @click="saveValue(candidate)"
                    >
                      保存规范值
                    </NButton>
                  </div>
                </td>
                <td>
                  <div v-if="edits[candidate.id]" style="min-width: 130px">
                    <NSelect
                      v-model:value="edits[candidate.id].value_kind"
                      :options="valueKindOptions"
                      size="small"
                      :disabled="candidate.status === 'applied'"
                    />
                    <NButton
                      size="tiny"
                      style="margin-top: 4px"
                      :disabled="candidate.status === 'applied'"
                      @click="recompute(candidate)"
                    >
                      重算
                    </NButton>
                  </div>
                </td>
                <td class="ps-wrap">
                  <span v-if="candidate.page !== null">第 {{ candidate.page }} 页</span>
                  <div v-if="candidate.evidence">{{ candidate.evidence }}</div>
                  <div v-if="candidate.review_note" class="ps-muted">{{ candidate.review_note }}</div>
                </td>
                <td>
                  <NTag size="small" :bordered="false" :type="statusType(candidate.status)">
                    {{ statusLabel(candidate.status) }}
                  </NTag>
                  <div v-if="candidate.status !== 'applied'" class="ps-row" style="gap: 4px; flex-wrap: wrap; margin-top: 6px">
                    <label v-if="candidate.variant_conflict" class="ps-muted" style="display: block">
                      <input v-model="variantConfirmed[candidate.id]" type="checkbox"> 已确认变体
                    </label>
                    <NButton
                      v-if="candidate.status !== 'approved'"
                      size="tiny"
                      type="primary"
                      @click="setStatus(candidate, 'approved')"
                    >
                      确认
                    </NButton>
                    <NButton
                      v-if="candidate.status !== 'rejected'"
                      size="tiny"
                      @click="setStatus(candidate, 'rejected')"
                    >
                      拒绝
                    </NButton>
                    <NButton
                      v-if="candidate.status === 'approved'"
                      size="tiny"
                      @click="setStatus(candidate, 'pending')"
                    >
                      撤销确认
                    </NButton>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="ps-actions">
          <NButton type="primary" :loading="applying" :disabled="!selectedApply.length" @click="apply">
            应用已确认参数
          </NButton>
          <span class="ps-muted">
            将使用当前物料 revision {{ props.revision }} 写入；应用前请确认分类、单位、条件和值类型。已拒绝或变体冲突参数不会写入。
          </span>
        </div>
      </div>
    </template>
    <div v-else-if="job?.status === 'completed'" class="ps-muted" style="margin-top: 10px">
      AI 未找到可审核的参数候选。
    </div>
  </div>
</template>
