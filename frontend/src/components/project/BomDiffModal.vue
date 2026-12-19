<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NButton, NInputNumber, NModal, NSelect, useDialog } from 'naive-ui'

import { aiApi, bomVersionsApi, exportUrl } from '@/api/endpoints'
import type {
  AiBomSummaryResponse,
  BomItemView,
  BomVersionDiffView,
  BomVersionSummary,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import {
  bomDiffChangeLabel,
  bomDiffFieldLabel,
  bomVersionStateLabel,
  formatDateTime,
  formatQuantity,
} from '@/utils/format'

const props = defineProps<{
  show: boolean
  versionId: string
  currentVersion: string
  versions: BomVersionSummary[]
}>()

const emit = defineEmits<{ (event: 'update:show', value: boolean): void }>()
const dialog = useDialog()

const selectedOtherId = ref<string | null>(null)
const plannedQuantity = ref<number | null>(1)
const aiSummary = ref<AiBomSummaryResponse | null>(null)
const aiLoading = ref(false)
const aiError = ref<unknown>(null)
const diff = ref<BomVersionDiffView | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)

const otherVersions = computed(() =>
  props.versions.filter((version) => version.id !== props.versionId),
)

const versionOptions = computed(() =>
  otherVersions.value.map((version) => ({
    label: `${version.version}（${bomVersionStateLabel(version.state)} · ${version.item_count} 项）`,
    value: version.id,
  })),
)

function pickDefault(): string | null {
  if (!otherVersions.value.length) return null
  const ordered = [...props.versions].sort((a, b) => a.created_at.localeCompare(b.created_at))
  const index = ordered.findIndex((version) => version.id === props.versionId)
  if (index < 0) return otherVersions.value[0]?.id ?? null
  const previous = ordered[index - 1]
  if (previous && previous.id !== props.versionId) return previous.id
  const next = ordered[index + 1]
  return next?.id ?? otherVersions.value[0]?.id ?? null
}

async function load(): Promise<void> {
  if (!selectedOtherId.value) {
    diff.value = null
    return
  }
  loading.value = true
  error.value = null
  try {
    diff.value = await bomVersionsApi.diff(
      props.versionId,
      selectedOtherId.value,
      plannedQuantity.value ?? 1,
    )
  } catch (err) {
    error.value = err
    diff.value = null
  } finally {
    loading.value = false
  }
}

function onSelect(value: string | null): void {
  selectedOtherId.value = value
  void load()
}

function onPlannedQuantityChange(): void {
  if (!selectedOtherId.value) return
  void load()
}

function summarize(): void {
  if (!diff.value || !selectedOtherId.value) return
  dialog.warning({
    title: 'AI 版本变更摘要',
    content:
      '确认把已计算的版本差异、用量影响和来源信息发送到配置的 AI Provider？只发送确定性计算结果，不会自动修改 BOM。',
    positiveText: '确认发送',
    negativeText: '取消',
    onPositiveClick: async () => {
      aiLoading.value = true
      aiError.value = null
      aiSummary.value = null
      try {
        aiSummary.value = await aiApi.bomDiffSummary({
          base_version_id: props.versionId,
          other_version_id: selectedOtherId.value!,
          planned_quantity: plannedQuantity.value ?? 1,
          confirm_send: true,
        })
      } catch (err) {
        aiError.value = err
      } finally {
        aiLoading.value = false
      }
    },
  })
}

watch(
  () => props.show,
  (visible) => {
    if (!visible) return
    diff.value = null
    error.value = null
    aiSummary.value = null
    aiError.value = null
    selectedOtherId.value = pickDefault()
    void load()
  },
)

function itemLabel(item: BomItemView | null): string {
  if (!item) return '—'
  if (item.part) return `${item.part.internal_code} · ${item.part.name}`
  if (item.child_version) {
    return `子 BOM ${item.child_version.project_code}/${item.child_version.bom_code}@${item.child_version.version}`
  }
  return item.raw_mpn ?? item.raw_name ?? item.raw_internal_code ?? '未匹配'
}

function dnpLabel(item: BomItemView | null): string {
  if (!item) return '—'
  return item.dnp ? 'DNP' : '贴装'
}

function close(): void {
  emit('update:show', false)
}
</script>

<template>
  <NModal
    :show="props.show"
    preset="card"
    :title="`BOM 版本差异：${props.currentVersion}`"
    :style="{ width: 'min(1100px, calc(100vw - 24px))' }"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <div class="ps-stack" style="gap: 12px">
      <div class="ps-row" style="align-items: flex-end">
        <div class="ps-field" style="max-width: 420px; min-width: 240px">
          <label class="ps-field-label">比较基准：当前版本 {{ props.currentVersion }} → 目标版本</label>
          <NSelect
            :value="selectedOtherId"
            :options="versionOptions"
            placeholder="选择要比较的版本"
            :loading="loading"
            @update:value="onSelect"
          />
        </div>
        <div class="ps-field" style="max-width: 180px">
          <label class="ps-field-label">计划制作数量（用于用量影响）</label>
          <NInputNumber
            v-model:value="plannedQuantity"
            :min="1"
            :precision="0"
            :show-button="false"
            style="width: 100%"
            @update:value="onPlannedQuantityChange"
          />
        </div>
      </div>
      <ErrorAlert :error="error" title="版本差异加载失败" />
      <div v-if="loading" class="ps-empty">正在计算差异…</div>
      <template v-else-if="diff">
        <div class="ps-row">
          <span class="ps-muted">
            {{ diff.base_version }}（基准）→ {{ diff.other_version }} ·
            {{ formatDateTime(diff.compared_at) }}
          </span>
        </div>
        <div class="ps-row">
          <span class="ps-hint-box">新增 {{ diff.summary.added }} 行</span>
          <span class="ps-hint-box">删除 {{ diff.summary.removed }} 行</span>
          <span class="ps-hint-box">变更 {{ diff.summary.changed }} 行</span>
          <span class="ps-hint-box">未变 {{ diff.summary.unchanged }} 行</span>
        </div>
        <div v-if="diff.changes.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>变化</th>
                <th>基准版本位号 / 物料</th>
                <th>目标版本位号 / 物料</th>
                <th class="ps-num">基准数量</th>
                <th class="ps-num">目标数量</th>
                <th>基准 / 目标 DNP</th>
                <th>变更字段</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(change, index) in diff.changes" :key="index">
                <td>{{ bomDiffChangeLabel(change.change_type) }}</td>
                <td class="ps-wrap">
                  <div class="ps-mono">{{ change.base?.designators || '—' }}</div>
                  <div>{{ itemLabel(change.base) }}</div>
                  <div v-if="!change.base" class="ps-muted">（无）</div>
                </td>
                <td class="ps-wrap">
                  <div class="ps-mono">{{ change.other?.designators || '—' }}</div>
                  <div>{{ itemLabel(change.other) }}</div>
                  <div v-if="!change.other" class="ps-muted">（无）</div>
                </td>
                <td class="ps-num">
                  {{
                    change.base
                      ? formatQuantity(change.base.quantity, change.base.unit)
                      : '—'
                  }}
                </td>
                <td class="ps-num">
                  {{
                    change.other
                      ? formatQuantity(change.other.quantity, change.other.unit)
                      : '—'
                  }}
                </td>
                <td>{{ dnpLabel(change.base) }} / {{ dnpLabel(change.other) }}</td>
                <td class="ps-wrap">
                  <span v-if="!change.changed_fields.length" class="ps-muted">—</span>
                  <div v-for="field in change.changed_fields" :key="field">
                    {{ bomDiffFieldLabel(field) }}
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">两个版本没有差异</div>

        <template v-if="diff.impact">
          <div class="ps-section-title" style="margin-top: 16px">
            <span>用量变化与缺料影响（计划数量 {{ diff.impact.planned_quantity }}）</span>
          </div>
          <div class="ps-row">
            <span class="ps-hint-box">
              新增短缺物料 {{ diff.impact.new_shortage_part_ids.length }} 项
            </span>
            <span class="ps-hint-box">
              父级引用 {{ diff.impact.parent_references.length }} 项
            </span>
            <span class="ps-hint-box">
              关联采购申请 {{ diff.impact.purchase_requests.length }} 项
            </span>
            <span class="ps-muted">
              待处理：{{ diff.impact.base_pending_count }} → {{ diff.impact.other_pending_count }}
              · 排除：{{ diff.impact.base_excluded_count }} → {{ diff.impact.other_excluded_count }}
            </span>
          </div>
          <div v-if="diff.impact.parts.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>物料</th>
                  <th>变化</th>
                  <th class="ps-num">基准需求</th>
                  <th class="ps-num">目标需求</th>
                  <th class="ps-num">差异</th>
                  <th class="ps-num">实时缺口</th>
                  <th class="ps-num">预计缺口</th>
                  <th>新短缺</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="part in diff.impact.parts" :key="part.part_id">
                  <td class="ps-wrap">
                    <span class="ps-mono">{{ part.internal_code }}</span>
                    <div>{{ part.name }}</div>
                    <div class="ps-muted">
                      {{ part.manufacturer_name ?? '—' }} / {{ part.mpn ?? '—' }}
                    </div>
                  </td>
                  <td>{{ part.change }}</td>
                  <td class="ps-num">{{ formatQuantity(part.base_requirement, part.base_unit) }}</td>
                  <td class="ps-num">{{ formatQuantity(part.other_requirement, part.base_unit) }}</td>
                  <td class="ps-num">{{ part.delta_requirement }}</td>
                  <td class="ps-num">{{ formatQuantity(part.other_realtime_shortage, part.base_unit) }}</td>
                  <td class="ps-num">{{ formatQuantity(part.other_projected_shortage, part.base_unit) }}</td>
                  <td>{{ part.new_shortage ? '是' : '否' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="diff.impact.parent_references.length" class="ps-hint-box">
            <div v-for="reference in diff.impact.parent_references" :key="`${reference.parent_bom_version_id}-${reference.bom_item_id}`">
              父级引用：{{ reference.project_code }}/{{ reference.parent_bom_code }}@{{ reference.parent_bom_version }}
              · 位号 {{ reference.designators || '—' }} · 引用 {{ reference.referenced_version }}
            </div>
          </div>
          <div v-if="diff.impact.purchase_requests.length" class="ps-hint-box">
            <div v-for="request in diff.impact.purchase_requests" :key="request.request_id">
              采购申请：{{ request.part_internal_code }} · {{ request.state }} · 申请
              {{ request.requested_qty }} / 已分配 {{ request.allocated_qty }} / 剩余 {{ request.remaining_qty }}
            </div>
          </div>
        </template>

        <div class="ps-row" style="margin-top: 8px">
          <NButton
            v-if="selectedOtherId"
            size="small"
            tag="a"
            :href="exportUrl('bom-diff', { bom_version_id: props.versionId, other_version_id: selectedOtherId, planned_quantity: plannedQuantity ?? 1, format: 'csv' })"
            secondary
          >
            导出差异 CSV
          </NButton>
          <NButton
            v-if="selectedOtherId"
            size="small"
            tag="a"
            :href="exportUrl('bom-diff', { bom_version_id: props.versionId, other_version_id: selectedOtherId, planned_quantity: plannedQuantity ?? 1, format: 'xlsx' })"
            secondary
          >
            导出差异 XLSX
          </NButton>
          <NButton secondary :loading="aiLoading" @click="summarize">AI 变更摘要</NButton>
          <span class="ps-muted">发送前需要确认，结果仅作辅助，不自动写入 BOM。</span>
        </div>
        <ErrorAlert :error="aiError" title="AI 摘要失败" />
        <div v-if="aiSummary" class="ps-hint-box">
          <div class="ps-strong">AI 摘要</div>
          <p>{{ aiSummary.summary }}</p>
          <div v-if="aiSummary.key_changes.length">
            <div class="ps-strong">关键变化</div>
            <ul>
              <li v-for="item in aiSummary.key_changes" :key="item">{{ item }}</li>
            </ul>
          </div>
          <div v-if="aiSummary.risks.length">
            <div class="ps-strong">风险</div>
            <ul>
              <li v-for="item in aiSummary.risks" :key="item">{{ item }}</li>
            </ul>
          </div>
          <div v-if="aiSummary.caveats.length || aiSummary.missing_information.length" class="ps-muted">
            注意：{{ [...aiSummary.caveats, ...aiSummary.missing_information].join('；') }}
          </div>
        </div>
      </template>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton @click="close">关闭</NButton>
      </div>
    </div>
  </NModal>
</template>
