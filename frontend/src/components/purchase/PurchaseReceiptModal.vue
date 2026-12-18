<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  NButton,
  NDatePicker,
  NInput,
  NModal,
  NSelect,
  useMessage,
} from 'naive-ui'

import { purchaseOrdersApi } from '@/api/endpoints'
import type {
  PurchaseOrderDetail,
  PurchaseReceiptResult,
  ReceiptDisposition,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import LocationSelect from '@/components/LocationSelect.vue'
import { dateStringFromMs, formatQuantity, purchaseOrderStateLabel } from '@/utils/format'
import { IdempotentRequest } from '@/utils/idempotency'
import { isPositiveDecimal } from '@/utils/workflow'

interface ReceiptRow {
  key: number
  purchase_item_id: string | null
  disposition: ReceiptDisposition
  quantity: string
  location_id: string | null
  lot_code: string
  external_lot: string
  mfg_date_ms: number | null
  expiry_date_ms: number | null
  reason: string
}

const props = defineProps<{
  show: boolean
  order: PurchaseOrderDetail
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'done', result: PurchaseReceiptResult): void
}>()

const message = useMessage()
const gate = new IdempotentRequest()
let nextRowKey = 1

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

const rows = ref<ReceiptRow[]>([])
const notes = ref('')
const error = ref<unknown>(null)
const submitting = ref(false)

const dispositionOptions = [
  { label: '合格入库（正常库位）', value: 'qualified' },
  { label: '隔离入库（隔离库位）', value: 'quarantine' },
  { label: '拒收（不改变库存）', value: 'rejected' },
]

const pendingItems = computed(() =>
  props.order.items.filter((item) => isPositiveDecimal(item.qty_pending)),
)

const itemOptions = computed(() =>
  pendingItems.value.map((item) => ({
    label: `${item.part_internal_code} · ${item.part_name}（待收 ${formatQuantity(item.qty_pending, item.part_base_unit)}）`,
    value: item.id,
  })),
)

function emptyRow(): ReceiptRow {
  return {
    key: nextRowKey++,
    purchase_item_id: pendingItems.value[0]?.id ?? null,
    disposition: 'qualified',
    quantity: pendingItems.value[0]?.qty_pending ?? '',
    location_id: null,
    lot_code: '',
    external_lot: '',
    mfg_date_ms: null,
    expiry_date_ms: null,
    reason: '',
  }
}

function initialize(): void {
  error.value = null
  notes.value = ''
  gate.reset()
  rows.value = pendingItems.value.map((item) => ({
    key: nextRowKey++,
    purchase_item_id: item.id,
    disposition: 'qualified',
    quantity: item.qty_pending,
    location_id: null,
    lot_code: '',
    external_lot: '',
    mfg_date_ms: null,
    expiry_date_ms: null,
    reason: '',
  }))
}

function addRow(): void {
  rows.value.push(emptyRow())
}

function removeRow(index: number): void {
  rows.value.splice(index, 1)
}

function onDispositionChange(row: ReceiptRow, value: ReceiptDisposition): void {
  row.disposition = value
  row.location_id = null
  if (value === 'rejected') {
    row.lot_code = ''
    row.external_lot = ''
    row.mfg_date_ms = null
    row.expiry_date_ms = null
  }
}

function onItemChange(row: ReceiptRow, value: string | null): void {
  row.purchase_item_id = value
}

function validate(): string[] {
  const errors: string[] = []
  if (!rows.value.length) {
    errors.push('请至少添加一条收货行')
    return errors
  }
  rows.value.forEach((row, index) => {
    const prefix = `第 ${index + 1} 行：`
    if (!row.purchase_item_id) {
      errors.push(`${prefix}请选择采购明细`)
      return
    }
    if (!isPositiveDecimal(row.quantity)) {
      errors.push(`${prefix}数量须为大于 0 的十进制数`)
    }
    if (row.disposition === 'rejected') {
      if (!row.reason.trim()) errors.push(`${prefix}拒收必须填写原因`)
      return
    }
    if (!row.location_id) errors.push(`${prefix}请选择库位`)
    if (!row.lot_code.trim()) errors.push(`${prefix}请填写批次号`)
    if (row.mfg_date_ms !== null && row.expiry_date_ms !== null) {
      const mfg = dateStringFromMs(row.mfg_date_ms)
      const expiry = dateStringFromMs(row.expiry_date_ms)
      if (mfg && expiry && expiry < mfg) errors.push(`${prefix}有效期早于生产日期`)
    }
  })
  return errors
}

async function submit(): Promise<void> {
  error.value = null
  const errors = validate()
  if (errors.length) {
    message.warning(errors[0])
    return
  }
  const items = rows.value.map((row) => {
    if (row.disposition === 'rejected') {
      return {
        purchase_item_id: row.purchase_item_id as string,
        disposition: row.disposition,
        quantity: row.quantity.trim(),
        reason: row.reason.trim(),
      }
    }
    return {
      purchase_item_id: row.purchase_item_id as string,
      disposition: row.disposition,
      quantity: row.quantity.trim(),
      location_id: row.location_id,
      lot_code: row.lot_code.trim(),
      external_lot: row.external_lot.trim() || null,
      mfg_date: dateStringFromMs(row.mfg_date_ms),
      expiry_date: dateStringFromMs(row.expiry_date_ms),
      reason: row.reason.trim() || null,
    }
  })
  const payload = {
    items,
    notes: notes.value.trim() || null,
  }
  submitting.value = true
  try {
    const result = await purchaseOrdersApi.confirmReceipt(
      props.order.id,
      payload,
      gate.keyFor(payload),
    )
    message.success(`收货已确认，订单状态：${purchaseOrderStateLabel(result.order.state)}`)
    gate.reset()
    visible.value = false
    emit('done', result)
  } catch (err) {
    error.value = err
  } finally {
    submitting.value = false
  }
}

watch(
  () => props.show,
  (show) => {
    if (show) initialize()
  },
)
</script>

<template>
  <NModal
    v-model:show="visible"
    preset="card"
    title="确认采购收货"
    :style="{ width: 'min(1000px, calc(100vw - 24px))' }"
    :content-style="{ maxHeight: '76vh', overflow: 'auto' }"
    :mask-closable="!submitting"
  >
    <div class="ps-stack" data-testid="receipt-modal" style="gap: 12px">
      <div class="ps-hint-box">
        订单 {{ order.order_no || order.id.slice(0, 8) }} · 供应商 {{ order.supplier_name }}。
        合格与隔离入库会增加采购已收数量并生成库存批次/流水（合格必须使用正常库位，隔离必须使用隔离库位）；
        拒收只记录收货明细与原因，不改变库存与已收数量。确认后不可修改或删除，提交使用幂等键，同一内容重试不会重复入库。
      </div>
      <ErrorAlert :error="error" title="收货确认失败" />
      <div v-if="!pendingItems.length" class="ps-empty">
        该订单没有待收数量（可能已收货、已取消或已关闭）。
      </div>
      <template v-else>
        <div class="ps-section-title">
          <span>收货行（{{ rows.length }}）</span>
          <NButton size="small" secondary type="primary" @click="addRow">添加收货行</NButton>
        </div>
        <div v-if="!rows.length" class="ps-empty">尚未添加收货行</div>
        <div class="ps-stack" style="gap: 10px">
          <div v-for="(row, index) in rows" :key="row.key" class="ps-subcard">
            <div class="ps-row" style="justify-content: space-between; margin-bottom: 8px">
              <span class="ps-muted">收货行 {{ index + 1 }}</span>
              <NButton size="tiny" secondary type="error" @click="removeRow(index)">
                移除
              </NButton>
            </div>
            <div class="ps-form-grid">
              <div class="ps-field">
                <label class="ps-field-label">采购明细（必填）</label>
                <NSelect
                  :value="row.purchase_item_id"
                  :options="itemOptions"
                  placeholder="选择采购明细"
                  filterable
                  @update:value="(value) => onItemChange(row, value)"
                />
              </div>
              <div class="ps-field">
                <label class="ps-field-label">处置方式（必填）</label>
                <NSelect
                  :data-testid="`receipt-disposition-${index}`"
                  :value="row.disposition"
                  :options="dispositionOptions"
                  @update:value="(value) => onDispositionChange(row, value)"
                />
              </div>
              <div class="ps-field">
                <label class="ps-field-label">数量（必填）</label>
                <NInput
                  v-model:value="row.quantity"
                  :input-props="{ id: `receipt-quantity-${index}` }"
                  placeholder="例如 10"
                />
              </div>
              <template v-if="row.disposition !== 'rejected'">
                <div class="ps-field">
                  <label class="ps-field-label">
                    库位（必填，{{ row.disposition === 'qualified' ? '仅正常库位' : '仅隔离库位' }}）
                  </label>
                  <LocationSelect
                    :data-testid="`receipt-location-${index}`"
                    :model-value="row.location_id"
                    :availability="row.disposition === 'qualified' ? 'normal' : 'quarantine'"
                    :placeholder="
                      row.disposition === 'qualified' ? '选择正常库位' : '选择隔离库位'
                    "
                    @update:model-value="(value) => (row.location_id = value)"
                  />
                </div>
                <div class="ps-field">
                  <label class="ps-field-label">批次号（必填）</label>
                  <NInput
                    v-model:value="row.lot_code"
                    :input-props="{ id: `receipt-lot-${index}` }"
                    placeholder="例如 PO-001-L1"
                  />
                </div>
                <div class="ps-field">
                  <label class="ps-field-label">外部批号（可选）</label>
                  <NInput
                    v-model:value="row.external_lot"
                    :input-props="{ id: `receipt-external-lot-${index}` }"
                  />
                </div>
                <div class="ps-field">
                  <label class="ps-field-label">生产日期（可选）</label>
                  <NDatePicker
                    v-model:value="row.mfg_date_ms"
                    type="date"
                    clearable
                    style="width: 100%"
                  />
                </div>
                <div class="ps-field">
                  <label class="ps-field-label">有效期（可选）</label>
                  <NDatePicker
                    v-model:value="row.expiry_date_ms"
                    type="date"
                    clearable
                    style="width: 100%"
                  />
                </div>
              </template>
              <div class="ps-field">
                <label class="ps-field-label">
                  {{ row.disposition === 'rejected' ? '拒收原因（必填）' : '原因 / 备注（可选）' }}
                </label>
                <NInput
                  v-model:value="row.reason"
                  :input-props="{ id: `receipt-reason-${index}` }"
                />
              </div>
            </div>
          </div>
        </div>
        <div class="ps-field">
          <label class="ps-field-label">收货备注（可选）</label>
          <NInput v-model:value="notes" />
        </div>
        <div class="ps-hint-box">
          同一采购明细可拆成多行，例如部分合格、部分隔离或部分拒收；同一明细所有合格+隔离数量合计不得超过待收数量。
          拒收行不计入已收数量。
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="submitting" @click="visible = false">取消</NButton>
          <NButton
            type="primary"
            :loading="submitting"
            :disabled="!rows.length"
            @click="submit"
          >
            确认收货
          </NButton>
        </div>
      </template>
    </div>
  </NModal>
</template>
