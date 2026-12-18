<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NAlert, NButton, NModal, NTag, useDialog, useMessage } from 'naive-ui'

import { attachmentsApi, directoryApi, externalApi } from '@/api/endpoints'
import type {
  CompareField,
  ExternalApplyRequest,
  ExternalCandidate,
  ExternalCompareResponse,
  PartDetail,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{
  show: boolean
  part: PartDetail
  candidate: ExternalCandidate | null
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'applied', part: PartDetail): void
  (event: 'links-updated'): void
}>()

const dialog = useDialog()
const message = useMessage()

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

const compare = ref<ExternalCompareResponse | null>(null)
const loading = ref(false)
const loadError = ref<unknown>(null)
const applyError = ref<unknown>(null)
const submitting = ref(false)
const selectedFields = ref<CompareField['field'][]>([])
const selectedParams = ref<number[]>([])
const createdManufacturerId = ref<string | null>(null)
const creatingManufacturer = ref(false)
const addedLinks = ref<string[]>([])
const addingLink = ref<string | null>(null)

const statusMeta: Record<string, { label: string; type: 'default' | 'success' | 'warning' | 'error' | 'info' }> = {
  ready: { label: '可映射', type: 'success' },
  not_mapped: { label: '无对应参数', type: 'default' },
  unit_unknown: { label: '单位缺失', type: 'warning' },
  unit_incompatible: { label: '单位冲突', type: 'error' },
  type_mismatch: { label: '类型不匹配', type: 'error' },
  precision_overflow: { label: '精度超限', type: 'error' },
  value_not_allowed: { label: '值不符合约束', type: 'error' },
  empty_external_value: { label: '外部值为空', type: 'default' },
}

const effectiveManufacturerId = computed(
  () => compare.value?.suggested_manufacturer_id ?? createdManufacturerId.value,
)

const manufacturerSelected = computed(() => selectedFields.value.includes('manufacturer'))
const manufacturerUnresolved = computed(
  () => manufacturerSelected.value && !effectiveManufacturerId.value,
)

const selectedFieldList = computed(() =>
  (compare.value?.fields ?? []).filter((item) => selectedFields.value.includes(item.field)),
)
const selectedParamList = computed(() =>
  (compare.value?.parameters ?? []).filter((item) =>
    selectedParams.value.includes(item.candidate_index),
  ),
)

const previewLines = computed(() => {
  const lines: string[] = []
  for (const field of selectedFieldList.value) {
    lines.push(`字段 ${field.label}: ${field.external_value ?? '（空）'}`)
  }
  for (const param of selectedParamList.value) {
    lines.push(
      `参数 ${param.definition_label ?? param.candidate_label}: ${param.converted_value ?? '—'} ${param.unit ?? ''}`.trim(),
    )
  }
  return lines
})

const criticalSelected = computed(() =>
  selectedFieldList.value.filter((item) => item.requires_explicit_confirmation),
)

const canSubmit = computed(
  () =>
    !submitting.value &&
    !loading.value &&
    !manufacturerUnresolved.value &&
    (selectedFields.value.length > 0 || selectedParams.value.length > 0),
)

function safeUrl(value: string | null): string | null {
  if (!value) return null
  return /^https?:\/\//i.test(value) ? value : null
}

async function loadCompare(): Promise<void> {
  const candidate = props.candidate
  if (!props.show || !candidate?.snapshot_id) return
  loading.value = true
  loadError.value = null
  applyError.value = null
  compare.value = null
  selectedFields.value = []
  selectedParams.value = []
  createdManufacturerId.value = null
  addedLinks.value = []
  try {
    compare.value = await externalApi.compare({
      part_id: props.part.id,
      snapshot_id: candidate.snapshot_id,
    })
  } catch (err) {
    loadError.value = err
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.show, props.candidate?.snapshot_id] as const,
  () => {
    if (props.show) void loadCompare()
  },
  { immediate: true },
)

function toggleField(field: CompareField): void {
  if (!field.selectable) return
  const current = selectedFields.value
  selectedFields.value = current.includes(field.field)
    ? current.filter((item) => item !== field.field)
    : [...current, field.field]
}

function toggleParam(index: number, selectable: boolean, equal: boolean | null): void {
  if (!selectable || equal === true) return
  const current = selectedParams.value
  selectedParams.value = current.includes(index)
    ? current.filter((item) => item !== index)
    : [...current, index]
}

function selectBlankFields(): void {
  if (!compare.value) return
  selectedFields.value = compare.value.fields
    .filter((field) => field.selectable && !field.local_value)
    .map((field) => field.field)
}

function selectDifferentFields(): void {
  if (!compare.value) return
  selectedFields.value = compare.value.fields
    .filter((field) => field.selectable && field.different)
    .map((field) => field.field)
}

function selectAllParameters(): void {
  if (!compare.value) return
  selectedParams.value = compare.value.parameters
    .filter((param) => param.selectable && param.equal !== true)
    .map((param) => param.candidate_index)
}

function clearSelection(): void {
  selectedFields.value = []
  selectedParams.value = []
}

async function createExternalManufacturer(): Promise<void> {
  const name = compare.value?.candidate.manufacturer
  if (!name) return
  creatingManufacturer.value = true
  applyError.value = null
  try {
    const manufacturer = await directoryApi.createManufacturer({ name })
    createdManufacturerId.value = manufacturer.id
    message.success(`已创建制造商 ${manufacturer.name}，并选择用于本次更新`)
  } catch (err) {
    applyError.value = err
  } finally {
    creatingManufacturer.value = false
  }
}

async function addExternalLink(url: string | null, title: string, docType: string): Promise<void> {
  const safe = safeUrl(url)
  if (!safe) return
  addingLink.value = safe
  applyError.value = null
  try {
    const form = new FormData()
    form.append('title', title)
    form.append('url', safe)
    form.append('doc_type', docType)
    await attachmentsApi.upload(props.part.id, form)
    addedLinks.value = [...addedLinks.value, safe]
    message.success('已关联为外部链接附件')
    emit('links-updated')
  } catch (err) {
    applyError.value = err
  } finally {
    addingLink.value = null
  }
}

async function performApply(): Promise<void> {
  const current = compare.value
  if (!current) return
  submitting.value = true
  applyError.value = null
  const payload: ExternalApplyRequest = {
    part_id: props.part.id,
    snapshot_id: current.snapshot_id,
    revision: current.revision,
    fields: selectedFields.value,
    parameter_indexes: selectedParams.value,
    manufacturer_id: manufacturerSelected.value
      ? (effectiveManufacturerId.value ?? null)
      : null,
  }
  try {
    const result = await externalApi.apply(payload)
    message.success('已应用所选外部信息')
    visible.value = false
    emit('applied', result.part)
  } catch (err) {
    applyError.value = err
  } finally {
    submitting.value = false
  }
}

function submit(): void {
  if (!canSubmit.value) {
    if (manufacturerUnresolved.value) {
      message.warning('本地不存在该制造商，请先创建或取消选择制造商字段')
    } else if (!selectedFields.value.length && !selectedParams.value.length) {
      message.warning('请至少选择一个字段或参数')
    }
    return
  }
  if (criticalSelected.value.length) {
    dialog.warning({
      title: '确认应用关键字段',
      content: `以下关键字段将按你的选择更新：${criticalSelected.value
        .map((item) => item.label)
        .join('、')}。系统不会自动覆盖未选择字段。`,
      positiveText: '确认应用',
      negativeText: '取消',
      onPositiveClick: () => void performApply(),
    })
    return
  }
  void performApply()
}
</script>

<template>
  <NModal
    v-model:show="visible"
    preset="card"
    title="外部信息对比与确认"
    :style="{ width: 'min(1120px, calc(100vw - 24px))' }"
    :mask-closable="!submitting"
  >
    <div class="ps-stack" style="gap: 12px">
      <ErrorAlert :error="loadError" title="外部信息对比加载失败" />
      <div v-if="loading" class="ps-empty">正在生成字段差异…</div>
      <template v-if="compare">
        <div class="ps-hint-box">
          <div>
            来源：<strong>{{ compare.provider }}</strong> · 外部 ID：
            <span class="ps-mono">{{ compare.external_id }}</span>
            <span v-if="compare.source_url" class="ps-muted">
              · <a
                class="ps-link"
                :href="safeUrl(compare.source_url) ?? undefined"
                target="_blank"
                rel="noopener noreferrer"
              >来源页面</a>
            </span>
          </div>
          <div class="ps-muted">
            查询时间 {{ formatDateTime(compare.queried_at) }} · 当前 revision {{ compare.revision }}。
            默认不勾选任何字段；未勾选的本地数据保持不变，空值不会覆盖非空字段。
          </div>
        </div>

        <NAlert
          v-if="compare.duplicate_candidates.length"
          type="warning"
          :bordered="false"
          title="注意：应用后可能与已有物料形成重复型号"
        >
          <div v-for="item in compare.duplicate_candidates" :key="item.id" class="ps-muted">
            {{ item.internal_code }} · {{ item.name }} · {{ item.manufacturer_name ?? '无制造商' }} / {{ item.mpn ?? '—' }}
          </div>
          <div class="ps-muted">系统不会自动合并物料档案。</div>
        </NAlert>

        <div class="ps-section-title">
          <span>字段差异</span>
          <div class="ps-actions">
            <NButton size="small" @click="selectBlankFields">选择本地空字段</NButton>
            <NButton size="small" @click="selectDifferentFields">选择全部差异字段</NButton>
            <NButton size="small" @click="clearSelection">清空选择</NButton>
          </div>
        </div>
        <div class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>选择</th>
                <th>字段</th>
                <th>当前本地数据</th>
                <th>外部候选数据</th>
                <th>差异</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="field in compare.fields" :key="field.field">
                <td>
                  <input
                    class="ps-checkbox"
                    type="checkbox"
                    :aria-label="`选择字段 ${field.label}`"
                    :checked="selectedFields.includes(field.field)"
                    :disabled="!field.selectable"
                    @change="toggleField(field)"
                  >
                </td>
                <td>
                  {{ field.label }}
                  <NTag
                    v-if="field.requires_explicit_confirmation"
                    size="small"
                    type="warning"
                    :bordered="false"
                  >
                    关键字段
                  </NTag>
                </td>
                <td class="ps-wrap">{{ field.local_value ?? '—' }}</td>
                <td class="ps-wrap">{{ field.external_value ?? '—' }}</td>
                <td>
                  <NTag
                    v-if="field.different"
                    size="small"
                    type="warning"
                    :bordered="false"
                  >
                    不同
                  </NTag>
                  <NTag v-else size="small" type="success" :bordered="false">一致</NTag>
                </td>
                <td class="ps-wrap">
                  <span v-if="field.reason" class="ps-muted">{{ field.reason }}</span>
                  <span v-else-if="field.different" class="ps-muted">需勾选后才会更新</span>
                  <span v-else class="ps-muted">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <NAlert v-if="manufacturerUnresolved" type="warning" :bordered="false">
          本地目录中没有名为“{{ compare.candidate.manufacturer }}”的制造商。请先创建该制造商，
          或取消勾选“制造商”字段。
          <div style="margin-top: 8px">
            <NButton
              size="small"
              type="warning"
              :loading="creatingManufacturer"
              @click="createExternalManufacturer"
            >
              创建制造商“{{ compare.candidate.manufacturer }}”
            </NButton>
          </div>
        </NAlert>

        <div class="ps-section-title">
          <span>技术参数映射（{{ compare.parameters.length }} 项）</span>
          <div class="ps-actions">
            <NButton size="small" @click="selectAllParameters">选择可映射参数</NButton>
            <span class="ps-muted">单位冲突、未匹配或类型不匹配的参数不可选择</span>
          </div>
        </div>
        <div v-if="!compare.parameters.length" class="ps-empty">
          外部候选没有可映射的技术参数。
        </div>
        <div v-else class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>选择</th>
                <th>参数</th>
                <th>本地值</th>
                <th>外部原值</th>
                <th>映射结果</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="param in compare.parameters" :key="param.candidate_index">
                <td>
                  <input
                    class="ps-checkbox"
                    type="checkbox"
                    :aria-label="`选择参数 ${param.candidate_label}`"
                    :checked="selectedParams.includes(param.candidate_index)"
                    :disabled="!param.selectable || param.equal === true"
                    @change="toggleParam(param.candidate_index, param.selectable, param.equal)"
                  >
                </td>
                <td>
                  <div>{{ param.definition_label ?? param.candidate_label }}</div>
                  <div class="ps-muted ps-mono">
                    {{ param.definition_key ?? param.candidate_key }}
                  </div>
                </td>
                <td>
                  {{ param.local_value ?? '—' }}
                  <span v-if="param.local_unit" class="ps-muted">{{ param.local_unit }}</span>
                </td>
                <td class="ps-wrap">
                  {{ param.raw_value }}
                  <span v-if="param.external_unit" class="ps-muted">{{ param.external_unit }}</span>
                </td>
                <td>
                  <span v-if="param.converted_value !== null">
                    {{ param.converted_value }} {{ param.unit ?? '' }}
                  </span>
                  <span v-else class="ps-muted">—</span>
                  <NTag
                    v-if="param.equal === true"
                    size="small"
                    :bordered="false"
                    style="margin-left: 4px"
                  >
                    与本地一致
                  </NTag>
                </td>
                <td class="ps-wrap">
                  <NTag
                    size="small"
                    :type="statusMeta[param.status]?.type ?? 'default'"
                    :bordered="false"
                  >
                    {{ statusMeta[param.status]?.label ?? param.status }}
                  </NTag>
                  <div v-if="param.reason" class="ps-muted">{{ param.reason }}</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="ps-section-title">
          <span>资料链接</span>
          <span class="ps-muted">按需确认后添加为外部链接附件，不会自动下载文件</span>
        </div>
        <div class="ps-card" style="padding: 12px">
          <div class="ps-stack" style="gap: 8px">
            <div v-if="!compare.candidate.datasheet_url && !compare.candidate.product_url && !compare.candidate.image_url" class="ps-muted">
              外部候选没有提供 Datasheet、产品页或图片链接。
            </div>
            <div
              v-for="link in [
                { key: 'datasheet', title: 'Datasheet', url: compare.candidate.datasheet_url, docType: 'datasheet' },
                { key: 'product', title: '产品页面', url: compare.candidate.product_url, docType: 'link' },
                { key: 'image', title: '图片链接', url: compare.candidate.image_url, docType: 'image' },
              ]"
              :key="link.key"
              class="ps-row"
              style="justify-content: space-between"
            >
              <div style="min-width: 0">
                <strong>{{ link.title }}</strong>
                <a
                  v-if="safeUrl(link.url)"
                  class="ps-link ps-wrap"
                  :href="safeUrl(link.url) ?? undefined"
                  target="_blank"
                  rel="noopener noreferrer"
                  style="margin-left: 8px"
                >
                  {{ link.url }}
                </a>
                <span v-else class="ps-muted">未提供</span>
              </div>
              <NButton
                v-if="safeUrl(link.url)"
                size="small"
                :loading="addingLink === link.url"
                :disabled="addedLinks.includes(String(link.url))"
                @click="addExternalLink(link.url, `外部资料：${link.title}（${compare.provider}）`, link.docType)"
              >
                {{ addedLinks.includes(String(link.url)) ? '已添加' : '添加为外部链接' }}
              </NButton>
            </div>
          </div>
        </div>

        <div class="ps-hint-box">
          <div class="ps-strong">更新预览（{{ previewLines.length }} 项）</div>
          <div v-if="!previewLines.length" class="ps-muted">尚未选择任何更新项。</div>
          <div v-for="line in previewLines" :key="line" class="ps-muted">· {{ line }}</div>
        </div>

        <ErrorAlert :error="applyError" title="应用外部信息失败" />
        <div class="ps-actions">
          <NButton @click="visible = false">取消</NButton>
          <NButton
            type="primary"
            :loading="submitting"
            :disabled="!canSubmit"
            @click="submit"
          >
            确认应用所选字段（{{ selectedFields.length + selectedParams.length }}）
          </NButton>
        </div>
      </template>
    </div>
  </NModal>
</template>
