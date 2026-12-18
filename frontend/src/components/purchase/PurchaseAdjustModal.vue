<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NButton, NInput, NModal, useMessage } from 'naive-ui'

import { purchaseOrdersApi } from '@/api/endpoints'
import type { PurchaseOrderDetail, PurchaseOrderItemView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { formatQuantity } from '@/utils/format'
import { isPositiveDecimal } from '@/utils/workflow'

interface AdjustRow {
  item: PurchaseOrderItemView
  new_quantity: string
}

const props = defineProps<{
  show: boolean
  order: PurchaseOrderDetail
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'done', order: PurchaseOrderDetail): void
}>()

const message = useMessage()

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

const rows = ref<AdjustRow[]>([])
const reason = ref('')
const error = ref<unknown>(null)
const submitting = ref(false)

function initialize(): void {
  error.value = null
  reason.value = ''
  rows.value = props.order.items.map((item) => ({
    item,
    new_quantity: item.qty_ordered,
  }))
}

function allocatedText(item: PurchaseOrderItemView): string {
  if (!item.allocations.length) return '—'
  return item.allocations
    .map(
      (allocation) =>
        `${allocation.allocated_qty}（${allocation.source_type}${
          allocation.project_code ? ` / ${allocation.project_code}` : ''
        }${allocation.bom_version ? ` / ${allocation.bom_version}` : ''}）`,
    )
    .join('；')
}

async function submit(): Promise<void> {
  error.value = null
  const changed = rows.value.filter(
    (row) => row.new_quantity.trim() !== row.item.qty_ordered,
  )
  if (!changed.length) {
    message.warning('请至少修改一条明细的数量')
    return
  }
  for (const row of changed) {
    if (!isPositiveDecimal(row.new_quantity)) {
      message.warning(`${row.item.part_internal_code} 的新数量须为大于 0 的十进制数`)
      return
    }
  }
  if (!reason.value.trim()) {
    message.warning('请填写调整原因（将记入审计日志）')
    return
  }
  submitting.value = true
  try {
    const saved = await purchaseOrdersApi.adjust(props.order.id, {
      items: changed.map((row) => ({
        purchase_item_id: row.item.id,
        quantity: row.new_quantity.trim(),
      })),
      reason: reason.value.trim(),
    })
    message.success('订单数量已调整并记录审计日志')
    visible.value = false
    emit('done', saved)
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
    title="调整已下单数量"
    :style="{ width: 'min(920px, calc(100vw - 24px))' }"
    :content-style="{ maxHeight: '74vh', overflow: 'auto' }"
    :mask-closable="!submitting"
  >
    <div class="ps-stack" style="gap: 12px">
      <div class="ps-hint-box">
        调整已下单数量属于受审计操作，必须填写原因。新数量不能低于“已收货 + 已取消”数量，也不能低于已分配给采购申请的来源数量。
        已下单数量不能直接覆盖，只能通过此调整或取消/部分关闭处理。
      </div>
      <ErrorAlert :error="error" title="调整数量失败" />
      <div class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr>
              <th>物料</th>
              <th class="ps-num">当前订购</th>
              <th class="ps-num">已收</th>
              <th class="ps-num">已取消</th>
              <th class="ps-num">待收</th>
              <th>已分配来源</th>
              <th>新数量</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.item.id">
              <td class="ps-wrap">
                <span class="ps-mono">{{ row.item.part_internal_code }}</span>
                <div class="ps-muted">{{ row.item.part_name }}</div>
              </td>
              <td class="ps-num">
                {{ formatQuantity(row.item.qty_ordered, row.item.part_base_unit) }}
              </td>
              <td class="ps-num">
                {{ formatQuantity(row.item.qty_received, row.item.part_base_unit) }}
              </td>
              <td class="ps-num">
                {{ formatQuantity(row.item.qty_cancelled, row.item.part_base_unit) }}
              </td>
              <td class="ps-num">
                {{ formatQuantity(row.item.qty_pending, row.item.part_base_unit) }}
              </td>
              <td class="ps-wrap">{{ allocatedText(row.item) }}</td>
              <td>
                <NInput v-model:value="row.new_quantity" size="small" />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="ps-field">
        <label class="ps-field-label">调整原因（必填）</label>
        <NInput
          v-model:value="reason"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 5 }"
          placeholder="例如 供应商交期变更，经确认减量"
        />
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="submitting" @click="visible = false">取消</NButton>
        <NButton type="primary" :loading="submitting" @click="submit">确认调整</NButton>
      </div>
    </div>
  </NModal>
</template>
