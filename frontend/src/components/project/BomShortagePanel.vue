<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import {
  NAlert,
  NButton,
  NInput,
  NInputNumber,
  NModal,
  NSelect,
  useDialog,
  useMessage,
} from 'naive-ui'
import { RouterLink } from 'vue-router'

import { isApiError } from '@/api/client'
import { aiApi, bomVersionsApi, exportUrl } from '@/api/endpoints'
import type {
  AiBomSummaryResponse,
  BomPathStepView,
  ShortageBasis,
  ShortageConversionResult,
  ShortageView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import {
  formatDateTime,
  formatQuantity,
  shortageBasisLabel,
  shortagePendingReasonLabel,
} from '@/utils/format'
import {
  isPositiveDecimal,
  shortageConversionCandidates,
  validateShortageConversionRows,
} from '@/utils/workflow'

const props = defineProps<{
  versionId: string
  canConvert: boolean
}>()

const message = useMessage()
const dialog = useDialog()

const plannedQuantity = ref<number | null>(1)
const aiSummary = ref<AiBomSummaryResponse | null>(null)
const aiLoading = ref(false)
const aiError = ref<unknown>(null)
const resultFilter = ref<'all' | 'shortage' | 'pending' | 'in_transit'>('all')

const resultFilterOptions = [
  { label: '全部结果', value: 'all' },
  { label: '仅缺料物料', value: 'shortage' },
  { label: '仅有在途物料', value: 'in_transit' },
  { label: '仅待处理行', value: 'pending' },
]
const shortage = ref<ShortageView | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)

const basisOptions = [
  { label: '实时缺口（仅扣减可用库存）', value: 'realtime' },
  { label: '预计缺口（再扣减在途数量）', value: 'projected' },
]

interface ConversionRow {
  part_id: string
  internal_code: string
  name: string
  base_unit: string
  max_quantity: string
  selected: boolean
  quantity: string
}

const conversion = reactive<{
  open: boolean
  basis: ShortageBasis
  notes: string
  rows: ConversionRow[]
  error: unknown
  validation: string[]
  submitting: boolean
  result: ShortageConversionResult | null
  duplicateRequestIds: string[]
}>({
  open: false,
  basis: 'realtime',
  notes: '',
  rows: [],
  error: null,
  validation: [],
  submitting: false,
  result: null,
  duplicateRequestIds: [],
})

const liveCandidates = computed(() =>
  shortage.value ? shortageConversionCandidates(shortage.value, conversion.basis) : [],
)

const selectedRows = computed(() => conversion.rows.filter((row) => row.selected))

const canOpenConversion = computed(() => {
  if (!shortage.value) return false
  return (
    shortageConversionCandidates(shortage.value, 'realtime').length > 0 ||
    shortageConversionCandidates(shortage.value, 'projected').length > 0
  )
})

const shortageCsvHref = computed(() => shortageExportUrl('csv'))
const shortageXlsxHref = computed(() => shortageExportUrl('xlsx'))

function shortageExportUrl(format: 'csv' | 'xlsx'): string {
  return exportUrl('shortage', {
    bom_version_id: props.versionId,
    planned_quantity: shortage.value?.planned_quantity,
    format,
  })
}

async function loadShortage(): Promise<void> {
  error.value = null
  const quantity = plannedQuantity.value
  if (quantity === null || !Number.isInteger(quantity) || quantity < 1) {
    message.warning('计划数量须为大于 0 的整数')
    return
  }
  loading.value = true
  try {
    shortage.value = await bomVersionsApi.shortage(props.versionId, quantity)
  } catch (err) {
    error.value = err
    shortage.value = null
  } finally {
    loading.value = false
  }
}

function initializeRows(): void {
  conversion.rows = liveCandidates.value.map((row) => ({
    part_id: row.part_id,
    internal_code: row.internal_code,
    name: row.name,
    base_unit: row.base_unit,
    max_quantity: row.quantity,
    selected: true,
    quantity: row.quantity,
  }))
  conversion.validation = []
  conversion.error = null
}

function openConversion(): void {
  if (!shortage.value) return
  conversion.open = true
  conversion.basis = 'realtime'
  conversion.notes = ''
  conversion.result = null
  conversion.duplicateRequestIds = []
  conversion.error = null
  conversion.validation = []
  initializeRows()
}

function onBasisChange(value: ShortageBasis): void {
  conversion.basis = value
  if (conversion.result) return
  initializeRows()
}

function toggleAll(selected: boolean): void {
  for (const row of conversion.rows) {
    row.selected = selected
  }
}

async function submitConversion(): Promise<void> {
  const current = shortage.value
  if (!current) return
  conversion.error = null
  conversion.validation = []
  conversion.duplicateRequestIds = []
  const rows = selectedRows.value
  if (!rows.length) {
    message.warning('请至少选择一个有缺口的物料')
    return
  }
  const errors = validateShortageConversionRows(
    rows.map((row) => ({ part_id: row.part_id, quantity: row.quantity })),
    current,
    conversion.basis,
  )
  if (errors.length) {
    conversion.validation = errors
    return
  }
  conversion.submitting = true
  try {
    const result = await bomVersionsApi.convertToPurchaseRequests(props.versionId, {
      planned_quantity: current.planned_quantity,
      basis: conversion.basis,
      items: rows.map((row) => ({ part_id: row.part_id, quantity: row.quantity.trim() })),
      notes: conversion.notes.trim() || null,
    })
    conversion.result = result
    message.success(`已创建 ${result.created.length} 条采购申请`)
  } catch (err) {
    conversion.error = err
    if (isApiError(err) && err.code === 'purchase_request_exists') {
      const details = err.details as { request_ids?: unknown } | null
      if (details && Array.isArray(details.request_ids)) {
        conversion.duplicateRequestIds = details.request_ids
          .filter((id): id is string => typeof id === 'string')
      }
    }
  } finally {
    conversion.submitting = false
  }
}

function partCode(partId: string): string {
  return shortage.value?.parts.find((part) => part.part_id === partId)?.internal_code ?? partId
}

function requestLink(requestId: string) {
  return { name: 'purchase', query: { tab: 'requests', request_id: requestId } }
}

function hasShortage(value: string): boolean {
  return isPositiveDecimal(value)
}

const visibleParts = computed(() => {
  const rows = shortage.value?.parts ?? []
  if (resultFilter.value === 'pending') return []
  if (resultFilter.value === 'shortage') {
    return rows.filter(
      (part) => hasShortage(part.realtime_shortage) || hasShortage(part.projected_shortage),
    )
  }
  if (resultFilter.value === 'in_transit') {
    return rows.filter((part) => hasShortage(part.in_transit))
  }
  return rows
})

function summarize(): void {
  const current = shortage.value
  if (!current) return
  dialog.warning({
    title: 'AI 缺料摘要',
    content:
      '确认将当前缺料分析结果、待处理/排除行及来源路径发送到配置的 AI Provider？该操作只读，不会生成采购申请或修改 BOM。',
    positiveText: '确认发送',
    negativeText: '取消',
    onPositiveClick: async () => {
      aiLoading.value = true
      aiError.value = null
      aiSummary.value = null
      try {
        aiSummary.value = await aiApi.bomShortageSummary({
          bom_version_id: props.versionId,
          planned_quantity: current.planned_quantity,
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

function pathLabel(path: BomPathStepView[]): string {
  return path
    .map((step) => `${step.bom_code}@${step.version}[${step.designators || '—'}]`)
    .join(' → ')
}

watch(
  () => props.versionId,
  () => {
    shortage.value = null
    error.value = null
    resultFilter.value = 'all'
  },
)
</script>

<template>
  <div class="ps-stack" style="gap: 12px">
    <div class="ps-card" style="margin-top: 0">
      <div class="ps-section-title">
        <span>缺料分析</span>
        <div class="ps-row">
          <NButton v-if="shortage" size="small" secondary :loading="aiLoading" @click="summarize">
            AI 缺料摘要
          </NButton>
          <NButton
            v-if="shortage"
            size="small"
            tag="a"
            :href="shortageCsvHref"
            secondary
          >
            导出缺料 CSV
          </NButton>
          <NButton
            v-if="shortage"
            size="small"
            tag="a"
            :href="shortageXlsxHref"
            secondary
          >
            导出缺料 XLSX
          </NButton>
        </div>
      </div>
      <div class="ps-toolbar">
        <div class="ps-field" style="max-width: 220px">
          <label class="ps-field-label">计划数量（整机 / 套数）</label>
          <NInputNumber
            v-model:value="plannedQuantity"
            :min="1"
            :precision="0"
            :show-button="false"
            placeholder="计划数量"
            style="width: 100%"
            @keyup.enter="loadShortage"
          />
        </div>
        <NButton type="primary" :loading="loading" @click="loadShortage">
          {{ shortage ? '重新计算' : '计算缺料' }}
        </NButton>
        <NButton
          v-if="canConvert"
          type="primary"
          secondary
          :disabled="!canOpenConversion"
          @click="openConversion"
        >
          转采购申请
        </NButton>
        <div class="ps-field" style="max-width: 190px">
          <label class="ps-field-label">结果筛选</label>
          <NSelect v-model:value="resultFilter" :options="resultFilterOptions" />
        </div>
        <span class="ps-muted">
          需求 = 单板用量 × 计划数量；可用量仅统计正常库位；在途量来自已下单/部分收货的采购订单。
        </span>
      </div>
      <div class="ps-hint-box" style="margin-top: 8px">
        实时缺口只扣减可用库存；预计缺口再扣减在途数量。预计缺口为 0 不代表库存已经到货，仅表示在途可覆盖。
        未匹配物料、单位不兼容或数量精度无法表示的 BOM 行会列为“待处理”，不会计入采购需求。
        多级 BOM 会按已锁定的子版本递归展开并聚合到最底层物料；DNP 行保留在 BOM 中但不计入需求，单独列为排除项。
      </div>
      <ErrorAlert :error="error" title="缺料分析失败" style="margin-top: 12px" />
      <div v-if="loading && !shortage" class="ps-empty">加载中…</div>
      <ErrorAlert :error="aiError" title="AI 缺料摘要失败" style="margin-top: 10px" />
      <div v-if="aiSummary" class="ps-hint-box" style="margin-top: 10px">
        <div class="ps-strong">AI 缺料摘要</div>
        <p>{{ aiSummary.summary }}</p>
        <div v-if="aiSummary.key_changes.length">
          <div class="ps-strong">要点</div>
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

      <template v-if="shortage">
        <dl class="ps-kv" style="margin-top: 14px">
          <dt>项目</dt>
          <dd>{{ shortage.project_code }} · {{ shortage.project_name }}</dd>
          <dt>BOM / 版本</dt>
          <dd>{{ shortage.bom_code }} · {{ shortage.bom_name }} / {{ shortage.version }}</dd>
          <dt>BOM 层级</dt>
          <dd>{{ shortage.is_multi_level ? '多级 BOM（已展开子版本）' : '单级 BOM' }}</dd>
          <dt>版本状态</dt>
          <dd><StatusTag kind="bomVersion" :value="shortage.state" /></dd>
          <dt>计划数量</dt>
          <dd>{{ shortage.planned_quantity }}</dd>
          <dt>计算时间</dt>
          <dd>{{ formatDateTime(shortage.calculated_at) }}</dd>
          <dt>齐套情况</dt>
          <dd>
            实时：{{ shortage.ready_now ? '已齐套' : '未齐套' }} ·
            预计：{{ shortage.ready_projected ? '可齐套' : '未齐套' }}
            <span v-if="shortage.pending.length" class="ps-muted">
              （仍有 {{ shortage.pending.length }} 条待处理行，结果不完整）
            </span>
          </dd>
        </dl>

        <template v-if="resultFilter !== 'pending'">
        <div class="ps-section-title" style="margin-top: 16px">
          <span>已匹配物料缺口（{{ visibleParts.length }} / {{ shortage.parts.length }}）</span>
        </div>
        <div v-if="visibleParts.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>物料</th>
                <th class="ps-num">单板用量</th>
                <th class="ps-num">需求</th>
                <th class="ps-num">实物库存</th>
                <th class="ps-num">可用库存</th>
                <th class="ps-num">在途</th>
                <th class="ps-num">实时缺口</th>
                <th class="ps-num">预计缺口</th>
                <th>库位分布</th>
                <th>位号</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="part in visibleParts" :key="part.part_id">
                <td class="ps-wrap">
                  <RouterLink
                    class="ps-link ps-mono"
                    :to="{ name: 'part-detail', params: { id: part.part_id } }"
                  >
                    {{ part.internal_code }}
                  </RouterLink>
                  <div>{{ part.name }}</div>
                  <div class="ps-muted">
                    {{ part.manufacturer_name ?? '—' }} / {{ part.mpn ?? '—' }}
                  </div>
                </td>
                <td class="ps-num">{{ formatQuantity(part.per_unit_quantity, part.base_unit) }}</td>
                <td class="ps-num">{{ formatQuantity(part.requirement, part.base_unit) }}</td>
                <td class="ps-num">{{ formatQuantity(part.physical_stock, part.base_unit) }}</td>
                <td class="ps-num">{{ formatQuantity(part.available_stock, part.base_unit) }}</td>
                <td class="ps-num">{{ formatQuantity(part.in_transit, part.base_unit) }}</td>
                <td
                  class="ps-num"
                  :style="hasShortage(part.realtime_shortage) ? 'color: var(--ps-danger); font-weight: 600' : ''"
                >
                  {{ formatQuantity(part.realtime_shortage, part.base_unit) }}
                </td>
                <td
                  class="ps-num"
                  :style="hasShortage(part.projected_shortage) ? 'color: var(--ps-warning); font-weight: 600' : ''"
                >
                  {{ formatQuantity(part.projected_shortage, part.base_unit) }}
                </td>
                <td class="ps-wrap">
                  <div v-if="part.stock_locations.length">
                    <div v-for="loc in part.stock_locations" :key="loc.location_id">
                      {{ loc.location_code }} {{ loc.location_name }}
                      <span v-if="loc.availability === 'quarantine'" class="ps-muted">（隔离）</span>
                      · {{ formatQuantity(loc.quantity, part.base_unit) }}
                    </div>
                  </div>
                  <span v-else class="ps-muted">—</span>
                  <div v-if="part.stock_lots?.length" class="ps-muted" style="margin-top: 4px">
                    批次：
                    <div v-for="lot in part.stock_lots" :key="`${lot.lot_id}-${lot.location_id}`">
                      {{ lot.lot_code }} / {{ lot.location_code }} · {{ formatQuantity(lot.quantity, part.base_unit) }}
                    </div>
                  </div>
                </td>
                <td class="ps-wrap">
                  <div>{{ part.designators.join(', ') || '—' }}</div>
                  <div
                    v-for="(source, index) in part.sources"
                    :key="`${part.part_id}-source-${index}`"
                    class="ps-muted"
                  >
                    {{ source.level }} 级来源：{{ pathLabel(source.path) }} ·
                    {{ formatQuantity(source.per_unit_quantity, part.base_unit) }}/台
                    <template v-if="source.root_multiplier !== '1'">
                      · 根乘数 {{ source.root_multiplier }}
                    </template>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">没有符合筛选条件的物料行</div>
        </template>

        <template v-if="resultFilter === 'all' || resultFilter === 'pending'">
        <div class="ps-section-title" style="margin-top: 16px">
          <span>待处理行（{{ shortage.pending.length }}）</span>
          <span class="ps-muted">不参与采购需求计算，请先在 BOM 明细中处理</span>
        </div>
        <div v-if="shortage.pending.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>位号</th>
                <th class="ps-num">数量</th>
                <th>原始字段</th>
                <th>已匹配物料</th>
                <th>原因</th>
                <th v-if="shortage.is_multi_level">路径</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(item, index) in shortage.pending"
                :key="`pending-${index}-${item.bom_item_id}`"
              >
                <td class="ps-wrap">{{ item.designators || '—' }}</td>
                <td class="ps-num">{{ formatQuantity(item.quantity, item.unit) }}</td>
                <td class="ps-wrap">
                  <div v-if="item.raw_internal_code">编号：{{ item.raw_internal_code }}</div>
                  <div v-if="item.raw_mpn">型号：{{ item.raw_mpn }}</div>
                  <div v-if="item.raw_manufacturer">制造商：{{ item.raw_manufacturer }}</div>
                  <div v-if="item.raw_name">名称：{{ item.raw_name }}</div>
                  <div v-if="item.raw_package">封装：{{ item.raw_package }}</div>
                  <span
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
                  </span>
                </td>
                <td class="ps-wrap">
                  <template v-if="item.part_id">
                    <RouterLink
                      class="ps-link ps-mono"
                      :to="{ name: 'part-detail', params: { id: item.part_id } }"
                    >
                      {{ item.part_internal_code }}
                    </RouterLink>
                    <div class="ps-muted">{{ item.part_name }}</div>
                  </template>
                  <span v-else class="ps-muted">未匹配</span>
                </td>
                <td>{{ shortagePendingReasonLabel(item.reason) }}</td>
                <td v-if="shortage.is_multi_level" class="ps-wrap ps-muted">
                  {{ pathLabel(item.path) }}
                </td>
                <td class="ps-wrap">{{ item.message }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">没有待处理行</div>
        </template>

        <template v-if="resultFilter === 'all' || resultFilter === 'pending'">
        <div class="ps-section-title" style="margin-top: 16px">
          <span>DNP / 停用 / 排除行（{{ shortage.excluded.length }}）</span>
          <span class="ps-muted">不贴片或已停用，不计入缺料需求但保留在 BOM 中</span>
        </div>
        <div v-if="shortage.excluded.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>位号</th>
                <th class="ps-num">数量</th>
                <th>物料</th>
                <th>原因</th>
                <th>路径</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(item, index) in shortage.excluded"
                :key="`excluded-${index}-${item.bom_item_id}`"
              >
                <td class="ps-wrap">{{ item.designators || '—' }}</td>
                <td class="ps-num">{{ formatQuantity(item.quantity, item.unit) }}</td>
                <td class="ps-wrap">
                  <template v-if="item.part_id">
                    <RouterLink
                      class="ps-link ps-mono"
                      :to="{ name: 'part-detail', params: { id: item.part_id } }"
                    >
                      {{ item.part_internal_code }}
                    </RouterLink>
                    <div class="ps-muted">{{ item.part_name }}</div>
                  </template>
                  <span v-else class="ps-muted">未匹配</span>
                </td>
                <td>{{ shortagePendingReasonLabel(item.reason) }}</td>
                <td class="ps-wrap ps-muted">{{ pathLabel(item.path) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">没有 DNP、停用或排除行</div>
        </template>
      </template>
    </div>

    <NModal
      v-model:show="conversion.open"
      preset="card"
      title="将缺料转化为采购申请"
      :style="{ width: 'min(900px, calc(100vw - 24px))' }"
      :mask-closable="!conversion.submitting"
    >
      <div v-if="shortage" class="ps-stack" data-testid="conversion-modal" style="gap: 12px">
        <div class="ps-hint-box">
          计划数量 {{ shortage.planned_quantity }} · 项目 {{ shortage.project_code }} / BOM
          {{ shortage.bom_code }} {{ shortage.version }}。选择实时或预计缺口作为计算基准；预计缺口会扣减在途数量。
          每条申请的数量不能超过所选基准下的缺口数量，服务端会再次校验。
        </div>
        <div class="ps-form-grid">
          <div class="ps-field">
            <label class="ps-field-label">计算基准</label>
            <NSelect
              :value="conversion.basis"
              :options="basisOptions"
              :disabled="Boolean(conversion.result)"
              @update:value="onBasisChange"
            />
          </div>
          <div class="ps-field ps-span-2">
            <label class="ps-field-label">备注（可选，写入生成的采购申请）</label>
            <NInput
              v-model:value="conversion.notes"
              :disabled="Boolean(conversion.result)"
              placeholder="例如 首批打样、请优先采购"
            />
          </div>
        </div>

        <ErrorAlert :error="conversion.error" title="生成采购申请失败" />
        <NAlert
          v-if="conversion.duplicateRequestIds.length"
          type="warning"
          :bordered="false"
          title="已存在相同缺料来源的采购申请"
        >
          该 BOM 版本、计划数量与基准下部分物料已经生成过采购申请，本次未创建新申请。可打开已有申请：
          <div class="ps-stack" style="gap: 4px; margin-top: 6px">
            <RouterLink
              v-for="requestId in conversion.duplicateRequestIds"
              :key="requestId"
              class="ps-link ps-mono"
              :to="requestLink(requestId)"
              @click="conversion.open = false"
            >
              采购申请 {{ requestId }}
            </RouterLink>
          </div>
        </NAlert>
        <NAlert
          v-if="conversion.validation.length"
          type="warning"
          :bordered="false"
          title="请修正以下数量"
        >
          <div v-for="item in conversion.validation" :key="item">· {{ item }}</div>
        </NAlert>
        <NAlert
          v-if="conversion.result"
          type="success"
          :bordered="false"
          :title="`已创建 ${conversion.result.created.length} 条采购申请（${shortageBasisLabel(conversion.result.basis)}）`"
        >
          <div class="ps-stack" style="gap: 4px">
            <RouterLink
              v-for="item in conversion.result.created"
              :key="item.purchase_request_id"
              class="ps-link"
              :to="requestLink(item.purchase_request_id)"
              @click="conversion.open = false"
            >
              {{ partCode(item.part_id) }} · 申请数量 {{ item.requested_qty }} · 查看采购申请
            </RouterLink>
          </div>
        </NAlert>

        <template v-if="!conversion.result">
          <div class="ps-row">
            <NButton size="tiny" @click="toggleAll(true)">全选</NButton>
            <NButton size="tiny" @click="toggleAll(false)">全不选</NButton>
            <span class="ps-muted">已选 {{ selectedRows.length }} / {{ conversion.rows.length }}</span>
          </div>
          <div class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th class="ps-check-cell"></th>
                  <th>物料</th>
                  <th class="ps-num">当前基准缺口</th>
                  <th>申请数量</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in conversion.rows" :key="row.part_id">
                  <td class="ps-check-cell">
                    <input
                      v-model="row.selected"
                      type="checkbox"
                      class="ps-checkbox"
                      :aria-label="`选择 ${row.internal_code}`"
                    />
                  </td>
                  <td>
                    <span class="ps-mono">{{ row.internal_code }}</span> · {{ row.name }}
                  </td>
                  <td class="ps-num">{{ formatQuantity(row.max_quantity, row.base_unit) }}</td>
                  <td>
                    <NInput
                      v-model:value="row.quantity"
                      size="small"
                      :disabled="!row.selected"
                      :placeholder="row.max_quantity"
                    />
                  </td>
                </tr>
                <tr v-if="!conversion.rows.length">
                  <td colspan="4">
                    <div class="ps-empty">当前基准下没有可转采购申请的缺口</div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>

        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="conversion.submitting" @click="conversion.open = false">
            {{ conversion.result ? '关闭' : '取消' }}
          </NButton>
          <NButton
            v-if="!conversion.result"
            type="primary"
            :loading="conversion.submitting"
            :disabled="!selectedRows.length"
            @click="submitConversion"
          >
            确认生成 {{ selectedRows.length }} 条采购申请
          </NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
