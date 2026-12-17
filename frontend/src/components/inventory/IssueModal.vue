<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, useMessage } from 'naive-ui'

import { inventoryApi } from '@/api/endpoints'
import type { IssueRequest, StockItemView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { formatQuantity } from '@/utils/format'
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
const form = reactive({ quantity: '', reason: '' })

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

function reset(): void {
  form.quantity = ''
  form.reason = ''
  error.value = null
  gate.reset()
}

watch(
  () => [props.show, props.stockItem?.id] as const,
  ([show]) => {
    if (show) reset()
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
    <div v-if="stockItem" class="ps-stack" style="gap: 12px">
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
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="submitting" @click="visible = false">取消</NButton>
        <NButton type="primary" :loading="submitting" @click="submit">确认出库</NButton>
      </div>
    </div>
  </NModal>
</template>
