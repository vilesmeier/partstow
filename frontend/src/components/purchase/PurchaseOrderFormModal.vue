<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, NSelect, useMessage } from 'naive-ui'

import { directoryApi, partsApi, purchaseOrdersApi } from '@/api/endpoints'
import type {
  PurchaseOrderDetail,
  SupplierPartView,
  SupplierView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PartSelect from '@/components/PartSelect.vue'
import { isPositiveDecimal } from '@/utils/workflow'

interface OrderLine {
  key: number
  part_id: string | null
  quantity: string
  supplier_part_id: string | null
  url: string
}

const props = defineProps<{
  show: boolean
  order: PurchaseOrderDetail | null
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'saved', order: PurchaseOrderDetail): void
}>()

const message = useMessage()
const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

const suppliers = ref<SupplierView[]>([])
const suppliersError = ref<unknown>(null)
const channelsByPart = ref<Record<string, SupplierPartView[]>>({})
const modalError = ref<unknown>(null)
const submitting = ref(false)
let nextLineKey = 1

const form = reactive<{
  supplier_id: string | null
  order_no: string
  notes: string
  lines: OrderLine[]
}>({
  supplier_id: null,
  order_no: '',
  notes: '',
  lines: [],
})

const supplierOptions = computed(() =>
  suppliers.value.map((supplier) => ({
    label: supplier.status === 'active' ? supplier.name : `${supplier.name}（已停用）`,
    value: supplier.id,
    disabled: supplier.status !== 'active',
  })),
)

function newLine(): OrderLine {
  return {
    key: nextLineKey++,
    part_id: null,
    quantity: '',
    supplier_part_id: null,
    url: '',
  }
}

function channelOptions(line: OrderLine) {
  if (!line.part_id || !form.supplier_id) return []
  return (channelsByPart.value[line.part_id] ?? [])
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

function onPartChange(line: OrderLine, value: string | null): void {
  line.part_id = value
  line.supplier_part_id = null
  line.url = ''
  if (line.part_id) void loadChannels(line.part_id)
}

function onChannelChange(line: OrderLine, value: string | null): void {
  line.supplier_part_id = value
  if (!line.part_id || !line.supplier_part_id) return
  const channel = (channelsByPart.value[line.part_id] ?? []).find(
    (row) => row.id === line.supplier_part_id,
  )
  if (channel?.url && !line.url.trim()) line.url = channel.url
}

function onSupplierChange(value: string | null): void {
  form.supplier_id = value
  for (const line of form.lines) line.supplier_part_id = null
}

function addLine(): void {
  form.lines.push(newLine())
}

function removeLine(index: number): void {
  form.lines.splice(index, 1)
}

function initialize(): void {
  channelsByPart.value = {}
  modalError.value = null
  const order = props.order
  if (order) {
    form.supplier_id = order.supplier_id
    form.order_no = order.order_no ?? ''
    form.notes = order.notes ?? ''
    form.lines = order.items.map((item) => ({
      key: nextLineKey++,
      part_id: item.part_id,
      quantity: item.qty_ordered,
      supplier_part_id: item.supplier_part_id,
      url: item.url ?? '',
    }))
    for (const line of form.lines) {
      if (line.part_id) void loadChannels(line.part_id)
    }
  } else {
    form.supplier_id = null
    form.order_no = ''
    form.notes = ''
    form.lines = [newLine()]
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

async function submit(): Promise<void> {
  modalError.value = null
  if (!form.supplier_id) {
    message.warning('请选择供应商')
    return
  }
  if (!form.lines.length) {
    message.warning('请至少添加一条明细')
    return
  }
  for (const [index, line] of form.lines.entries()) {
    if (!line.part_id) {
      message.warning(`第 ${index + 1} 行请选择物料`)
      return
    }
    if (!isPositiveDecimal(line.quantity)) {
      message.warning(`第 ${index + 1} 行数量须为大于 0 的十进制数`)
      return
    }
    if (line.url.trim() && !/^https?:\/\/\S+$/i.test(line.url.trim())) {
      message.warning(`第 ${index + 1} 行链接须以 http:// 或 https:// 开头`)
      return
    }
  }
  const items = form.lines.map((line) => ({
    part_id: line.part_id as string,
    quantity: line.quantity.trim(),
    supplier_part_id: line.supplier_part_id || null,
    url: line.url.trim() || null,
  }))
  const payload = {
    supplier_id: form.supplier_id,
    order_no: form.order_no.trim() || null,
    notes: form.notes.trim() || null,
    items,
  }
  submitting.value = true
  try {
    const saved = props.order
      ? await purchaseOrdersApi.update(props.order.id, payload)
      : await purchaseOrdersApi.create(payload)
    message.success(props.order ? '草稿订单已更新' : '草稿订单已创建')
    visible.value = false
    emit('saved', saved)
  } catch (err) {
    modalError.value = err
  } finally {
    submitting.value = false
  }
}

watch(
  () => props.show,
  (show) => {
    if (show) {
      initialize()
      void loadSuppliers()
    }
  },
)
</script>

<template>
  <NModal
    v-model:show="visible"
    preset="card"
    :title="order ? '编辑草稿采购订单' : '新建草稿采购订单'"
    :style="{ width: 'min(980px, calc(100vw - 24px))' }"
    :content-style="{ maxHeight: '74vh', overflow: 'auto' }"
    :mask-closable="!submitting"
  >
    <div class="ps-stack" style="gap: 12px">
      <ErrorAlert :error="modalError" title="保存采购订单失败" />
      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label">供应商（必填）</label>
          <NSelect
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
          <NInput v-model:value="form.order_no" placeholder="例如 PO-2026-001" />
        </div>
        <div class="ps-field ps-span-2">
          <label class="ps-field-label">备注（可选）</label>
          <NInput v-model:value="form.notes" placeholder="仅内部备注，不记录价格" />
        </div>
      </div>

      <div class="ps-section-title">
        <span>订单明细（{{ form.lines.length }}）</span>
        <NButton size="small" secondary type="primary" @click="addLine">添加明细</NButton>
      </div>
      <div class="ps-stack" style="gap: 10px">
        <div v-for="(line, index) in form.lines" :key="line.key" class="ps-subcard">
          <div class="ps-row" style="justify-content: space-between; margin-bottom: 8px">
            <span class="ps-muted">明细 {{ index + 1 }}</span>
            <NButton
              size="tiny"
              secondary
              type="error"
              :disabled="form.lines.length <= 1"
              @click="removeLine(index)"
            >
              移除
            </NButton>
          </div>
          <div class="ps-form-grid">
            <div class="ps-field">
              <label class="ps-field-label">物料（必填）</label>
              <PartSelect
                :model-value="line.part_id"
                @update:model-value="(value) => onPartChange(line, value)"
              />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">数量（必填）</label>
              <NInput v-model:value="line.quantity" placeholder="例如 100" />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">供应商渠道（可选）</label>
              <NSelect
                :value="line.supplier_part_id"
                :options="channelOptions(line)"
                :disabled="!form.supplier_id || !line.part_id"
                placeholder="选择该供应商下的渠道"
                clearable
                filterable
                @update:value="(value) => onChannelChange(line, value)"
              />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">商品链接（可选，http/https）</label>
              <NInput v-model:value="line.url" placeholder="https://..." />
            </div>
          </div>
        </div>
      </div>
      <div class="ps-hint-box">
        手工订单以草稿状态创建，可继续编辑；确认后才进入“已下单”并计入在途数量。
        供应商渠道与链接仅用于采购参考，不记录价格、金额或成本。
        <template v-if="order">
          保存时会按当前明细整体覆盖草稿订单的明细行。
        </template>
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="submitting" @click="visible = false">取消</NButton>
        <NButton type="primary" :loading="submitting" @click="submit">
          {{ order ? '保存草稿' : '创建草稿' }}
        </NButton>
      </div>
    </div>
  </NModal>
</template>
