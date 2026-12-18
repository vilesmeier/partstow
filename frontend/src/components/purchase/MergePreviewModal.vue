<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import {
  NAlert,
  NButton,
  NDatePicker,
  NInput,
  NModal,
  NSelect,
  useMessage,
} from 'naive-ui'

import { directoryApi, partsApi, purchaseOrdersApi, purchaseRequestsApi } from '@/api/endpoints'
import type {
  PurchaseMergePreview,
  PurchaseOrderDetail,
  ShortageBasis,
  SupplierPartView,
  SupplierView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import {
  formatDateTime,
  formatQuantity,
  isoFromMs,
  shortageBasisLabel,
} from '@/utils/format'
import { isPositiveDecimal } from '@/utils/workflow'

interface ChannelForm {
  supplier_part_id: string | null
  url: string
}

const props = defineProps<{
  show: boolean
  requestIds: string[]
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'created', order: PurchaseOrderDetail): void
}>()

const message = useMessage()
const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

const basis = ref<ShortageBasis>('realtime')
const preview = ref<PurchaseMergePreview | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)

const suppliers = ref<SupplierView[]>([])
const suppliersError = ref<unknown>(null)
const channelsByPart = ref<Record<string, SupplierPartView[]>>({})
const channels = ref<Record<string, ChannelForm>>({})

const form = reactive({
  supplier_id: null as string | null,
  order_no: '',
  notes: '',
  ordered_at_ms: null as number | null,
})

const createError = ref<unknown>(null)
const submitting = ref(false)
let previewSequence = 0

const basisOptions = [
  { label: '实时缺口（仅扣减可用库存）', value: 'realtime' },
  { label: '预计缺口（再扣减在途数量）', value: 'projected' },
]

const supplierOptions = computed(() =>
  suppliers.value.map((supplier) => ({
    label: supplier.status === 'active' ? supplier.name : `${supplier.name}（已停用）`,
    value: supplier.id,
    disabled: supplier.status !== 'active',
  })),
)

const orderableParts = computed(
  () => preview.value?.parts.filter((part) => isPositiveDecimal(part.order_qty)) ?? [],
)

function channelOptions(partId: string) {
  if (!form.supplier_id) return []
  return (channelsByPart.value[partId] ?? [])
    .filter((channel) => channel.supplier_id === form.supplier_id)
    .map((channel) => ({
      label: channel.url ? `${channel.sku} · ${channel.url}` : channel.sku,
      value: channel.id,
    }))
}

async function loadChannels(partId: string): Promise<void> {
  if (channelsByPart.value[partId]) return
  try {
    const rows = await partsApi.supplierParts(partId)
    channelsByPart.value = { ...channelsByPart.value, [partId]: rows }
  } catch {
    channelsByPart.value = { ...channelsByPart.value, [partId]: [] }
  }
}

function ensureChannels(): void {
  const next: Record<string, ChannelForm> = {}
  for (const part of orderableParts.value) {
    next[part.part_id] = channels.value[part.part_id] ?? {
      supplier_part_id: null,
      url: '',
    }
  }
  channels.value = next
}

async function loadPreview(): Promise<void> {
  const sequence = ++previewSequence
  loading.value = true
  error.value = null
  createError.value = null
  try {
    const result = await purchaseRequestsApi.mergePreview({
      request_ids: props.requestIds,
      basis: basis.value,
    })
    if (sequence !== previewSequence) return
    preview.value = result
    ensureChannels()
    if (form.supplier_id) {
      for (const part of orderableParts.value) void loadChannels(part.part_id)
    }
  } catch (err) {
    if (sequence !== previewSequence) return
    preview.value = null
    error.value = err
  } finally {
    if (sequence === previewSequence) loading.value = false
  }
}

async function loadSuppliers(): Promise<void> {
  try {
    const page = await directoryApi.listSuppliers({
      page: 1,
      page_size: 100,
      sort: 'name',
    })
    suppliers.value = page.items
    suppliersError.value = null
  } catch (err) {
    suppliers.value = []
    suppliersError.value = err
  }
}

function onBasisChange(value: ShortageBasis): void {
  basis.value = value
  preview.value = null
  void loadPreview()
}

async function onSupplierChange(value: string | null): Promise<void> {
  form.supplier_id = value
  for (const partId of Object.keys(channels.value)) {
    channels.value[partId] = {
      supplier_part_id: null,
      url: channels.value[partId]?.url ?? '',
    }
  }
  if (value) {
    await Promise.all(orderableParts.value.map((part) => loadChannels(part.part_id)))
  }
}

function onChannelChange(partId: string, value: string | null): void {
  const current = channels.value[partId] ?? { supplier_part_id: null, url: '' }
  current.supplier_part_id = value
  if (value) {
    const channel = (channelsByPart.value[partId] ?? []).find((row) => row.id === value)
    if (channel?.url && !current.url.trim()) current.url = channel.url
  }
  channels.value = { ...channels.value, [partId]: current }
}

function onUrlInput(partId: string, value: string): void {
  channels.value = {
    ...channels.value,
    [partId]: {
      supplier_part_id: channels.value[partId]?.supplier_part_id ?? null,
      url: value,
    },
  }
}

async function createOrder(): Promise<void> {
  createError.value = null
  if (!preview.value) return
  if (!form.supplier_id) {
    message.warning('请选择供应商')
    return
  }
  if (!orderableParts.value.length) {
    message.warning('当前基准下没有需要下单的数量')
    return
  }
  for (const part of orderableParts.value) {
    const channel = channels.value[part.part_id]
    if (channel?.url.trim() && !/^https?:\/\/\S+$/i.test(channel.url.trim())) {
      message.warning(`${part.part_internal_code} 的商品链接须以 http:// 或 https:// 开头`)
      return
    }
  }
  const channelsPayload = orderableParts.value
    .map((part) => {
      const channel = channels.value[part.part_id]
      if (!channel || (!channel.supplier_part_id && !channel.url.trim())) return null
      return {
        part_id: part.part_id,
        supplier_part_id: channel.supplier_part_id || null,
        url: channel.url.trim() || null,
      }
    })
    .filter((item): item is NonNullable<typeof item> => item !== null)

  const payload = {
    supplier_id: form.supplier_id,
    order_no: form.order_no.trim() || null,
    ordered_at: isoFromMs(form.ordered_at_ms),
    notes: form.notes.trim() || null,
    request_ids: preview.value.request_ids,
    basis: preview.value.basis,
    channels: channelsPayload,
  }
  submitting.value = true
  try {
    const created = await purchaseOrdersApi.createFromRequests(payload)
    message.success('已生成已下单状态的采购订单')
    visible.value = false
    emit('created', created)
  } catch (err) {
    createError.value = err
  } finally {
    submitting.value = false
  }
}

watch(
  () => props.show,
  (show) => {
    if (!show) return
    basis.value = 'realtime'
    preview.value = null
    error.value = null
    createError.value = null
    channelsByPart.value = {}
    channels.value = {}
    form.supplier_id = null
    form.order_no = ''
    form.notes = ''
    form.ordered_at_ms = null
    void loadSuppliers()
    if (props.requestIds.length) void loadPreview()
  },
)
</script>

<template>
  <NModal
    v-model:show="visible"
    preset="card"
    title="合并已确认采购申请并下单"
    :style="{ width: 'min(1120px, calc(100vw - 24px))' }"
    :content-style="{ maxHeight: '78vh', overflow: 'auto' }"
    :mask-closable="!submitting"
  >
    <div class="ps-stack" data-testid="merge-modal" style="gap: 12px">
      <NAlert type="info" :bordered="false" title="合并下单没有草稿阶段">
        通过合并预览创建的采购订单会直接进入“已下单（ordered）”状态，并按各申请剩余数量比例写入不可变的来源分配。
        如需可编辑的草稿订单，请改用“新建草稿订单”。
      </NAlert>
      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label">缺口基准（选择后重新计算预览）</label>
          <NSelect
            :value="basis"
            :options="basisOptions"
            :loading="loading"
            @update:value="onBasisChange"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">已选已确认申请</label>
          <div class="ps-hint-box">{{ requestIds.length }} 条</div>
        </div>
      </div>
      <div class="ps-hint-box">
        合并预览按物料汇总，并对相同缺料来源去重：来源需求合计只计算一次，可用库存与在途库存也只扣减一次。
        “待分配（before）”为所选申请尚未分配的剩余数量；“本次采购（after）”为所选基准下的缺口；
        建议下单量受申请剩余数量上限约束，未覆盖量表示缺口超出可申请余额的部分。
      </div>
      <ErrorAlert :error="error" title="合并预览失败" />
      <div v-if="loading && !preview" class="ps-empty">正在计算合并预览…</div>

      <template v-if="preview">
        <div class="ps-row">
          <span class="ps-muted">
            基准：{{ shortageBasisLabel(preview.basis) }} · 计算时间
            {{ formatDateTime(preview.calculated_at) }} · 申请数 {{ preview.request_ids.length }}
          </span>
          <NButton size="tiny" :loading="loading" @click="loadPreview">重新计算</NButton>
        </div>

        <div v-if="!preview.parts.length" class="ps-empty">所选申请没有可合并的物料</div>
        <div class="ps-stack" style="gap: 12px">
          <div v-for="part in preview.parts" :key="part.part_id" class="ps-subcard">
            <div class="ps-row" style="justify-content: space-between">
              <div>
                <span class="ps-mono ps-strong">{{ part.part_internal_code }}</span>
                <span style="margin-left: 6px">{{ part.part_name }}</span>
                <span class="ps-muted" style="margin-left: 6px">
                  {{ part.part_manufacturer_name ?? '—' }} / {{ part.part_mpn ?? '—' }} /
                  {{ part.part_package ?? '—' }}
                </span>
              </div>
              <StatusTag
                v-if="part.part_status !== 'active'"
                kind="part"
                :value="part.part_status"
              />
            </div>
            <dl class="ps-kv" style="margin-top: 8px">
              <dt>来源需求合计</dt>
              <dd>{{ formatQuantity(part.source_demand_qty, part.part_base_unit) }}</dd>
              <dt>待分配（before）</dt>
              <dd>{{ formatQuantity(part.before_qty, part.part_base_unit) }}</dd>
              <dt>可用库存</dt>
              <dd>{{ formatQuantity(part.available_qty, part.part_base_unit) }}</dd>
              <dt>在途库存</dt>
              <dd>{{ formatQuantity(part.in_transit_qty, part.part_base_unit) }}</dd>
              <dt>实时缺口</dt>
              <dd>{{ formatQuantity(part.realtime_shortage, part.part_base_unit) }}</dd>
              <dt>预计缺口</dt>
              <dd>{{ formatQuantity(part.projected_shortage, part.part_base_unit) }}</dd>
              <dt>本次采购（after）</dt>
              <dd>{{ formatQuantity(part.after_qty, part.part_base_unit) }}</dd>
              <dt>建议下单量</dt>
              <dd>
                <strong>{{ formatQuantity(part.order_qty, part.part_base_unit) }}</strong>
              </dd>
              <dt>未覆盖量</dt>
              <dd>{{ formatQuantity(part.uncovered_qty, part.part_base_unit) }}</dd>
            </dl>
            <div style="margin-top: 10px">
              <div class="ps-muted">来源申请</div>
              <div class="ps-table-wrap" style="margin-top: 4px">
                <table class="ps-table">
                  <thead>
                    <tr>
                      <th>来源类型</th>
                      <th>项目 / BOM / 版本</th>
                      <th class="ps-num">计划 / 基准</th>
                      <th class="ps-num">申请</th>
                      <th class="ps-num">已分配</th>
                      <th class="ps-num">剩余</th>
                      <th class="ps-num">来源需求</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="source in part.sources" :key="source.request_id">
                      <td><StatusTag kind="requestSource" :value="source.source_type" /></td>
                      <td class="ps-wrap">
                        <template v-if="source.project_code">
                          {{ source.project_code }} / {{ source.bom_code }} {{ source.bom_version }}
                        </template>
                        <span v-else class="ps-muted">—</span>
                      </td>
                      <td class="ps-num">
                        <template v-if="source.planned_quantity">
                          {{ source.planned_quantity }} / {{ source.basis ?? '—' }}
                        </template>
                        <span v-else class="ps-muted">—</span>
                      </td>
                      <td class="ps-num">
                        {{ formatQuantity(source.requested_qty, part.part_base_unit) }}
                      </td>
                      <td class="ps-num">
                        {{ formatQuantity(source.allocated_qty, part.part_base_unit) }}
                      </td>
                      <td class="ps-num">
                        {{ formatQuantity(source.remaining_qty, part.part_base_unit) }}
                      </td>
                      <td class="ps-num">
                        {{ formatQuantity(source.source_demand_qty, part.part_base_unit) }}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <div style="margin-top: 8px">
              <div class="ps-muted">建议分配</div>
              <div v-if="part.allocations.length" class="ps-row" style="margin-top: 4px">
                <span
                  v-for="allocation in part.allocations"
                  :key="allocation.purchase_request_id"
                  class="ps-hint-box"
                >
                  申请 {{ allocation.purchase_request_id.slice(0, 8) }}… →
                  {{ formatQuantity(allocation.quantity, part.part_base_unit) }}
                </span>
              </div>
              <div v-else class="ps-muted">无需分配（下单量为 0）</div>
            </div>
          </div>
        </div>

        <div v-if="!orderableParts.length" class="ps-hint-box">
          当前基准下没有需要下单的数量（可用库存/在途已覆盖需求，或所选申请已全部被分配）。
          可切换基准或取消订单创建，返回调整所选申请。
        </div>

        <div class="ps-card">
          <div class="ps-section-title"><span>订单信息</span></div>
          <ErrorAlert :error="createError" title="创建采购订单失败" style="margin-bottom: 10px" />
          <div class="ps-form-grid">
            <div class="ps-field">
              <label class="ps-field-label">供应商（必填）</label>
              <NSelect
                data-testid="merge-supplier-select"
                :value="form.supplier_id"
                :options="supplierOptions"
                placeholder="选择供应商"
                filterable
                @update:value="onSupplierChange"
              />
              <span v-if="suppliersError" class="ps-muted" style="color: var(--ps-danger)">
                供应商选项加载失败
              </span>
            </div>
            <div class="ps-field">
              <label class="ps-field-label">订单号（可选）</label>
              <NInput v-model:value="form.order_no" placeholder="例如 PO-2026-002" />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">下单时间（可选，默认当前时间）</label>
              <NDatePicker
                v-model:value="form.ordered_at_ms"
                type="datetime"
                clearable
                style="width: 100%"
              />
            </div>
            <div class="ps-field ps-span-2">
              <label class="ps-field-label">备注（可选）</label>
              <NInput v-model:value="form.notes" placeholder="仅内部备注，不记录价格" />
            </div>
          </div>

          <template v-if="orderableParts.length">
            <div class="ps-section-title" style="margin-top: 14px">
              <span>供应商渠道（可选，逐物料）</span>
              <span class="ps-muted">
                {{ form.supplier_id ? '仅显示所选供应商的渠道' : '请先选择供应商' }}
              </span>
            </div>
            <div class="ps-stack" style="gap: 10px">
              <div
                v-for="part in orderableParts"
                :key="part.part_id"
                class="ps-subcard"
              >
                <div class="ps-row" style="margin-bottom: 6px">
                  <span class="ps-mono">{{ part.part_internal_code }}</span>
                  <span>{{ part.part_name }}</span>
                  <span class="ps-muted">
                    建议下单 {{ formatQuantity(part.order_qty, part.part_base_unit) }}
                  </span>
                </div>
                <div class="ps-form-grid">
                  <div class="ps-field">
                    <label class="ps-field-label">供应商渠道</label>
                    <NSelect
                      :value="channels[part.part_id]?.supplier_part_id ?? null"
                      :options="channelOptions(part.part_id)"
                      :disabled="!form.supplier_id"
                      placeholder="不指定渠道"
                      clearable
                      filterable
                      @update:value="(value) => onChannelChange(part.part_id, value)"
                    />
                  </div>
                  <div class="ps-field">
                    <label class="ps-field-label">商品链接（可选，http/https）</label>
                    <NInput
                      :value="channels[part.part_id]?.url ?? ''"
                      placeholder="https://..."
                      @update:value="(value) => onUrlInput(part.part_id, value)"
                    />
                  </div>
                </div>
              </div>
            </div>
          </template>
        </div>

        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="submitting" @click="visible = false">取消</NButton>
          <NButton
            type="primary"
            :loading="submitting"
            :disabled="!orderableParts.length || !form.supplier_id || loading"
            @click="createOrder"
          >
            直接生成已下单订单（{{ orderableParts.length }} 个物料）
          </NButton>
        </div>
      </template>
    </div>
  </NModal>
</template>
