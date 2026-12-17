<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, useMessage } from 'naive-ui'

import { inventoryApi } from '@/api/endpoints'
import type { StockItemView, TransferRequest } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import LocationSelect from '@/components/LocationSelect.vue'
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
const form = reactive({ location_id: null as string | null, quantity: '', reason: '' })

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

function reset(): void {
  form.location_id = null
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
  if (!form.location_id) {
    message.warning('请选择目标库位')
    return
  }
  if (form.location_id === item.location_id) {
    message.warning('目标库位不能与源库位相同')
    return
  }
  if (!form.quantity.trim()) {
    message.warning('请填写移库数量')
    return
  }
  const payload: TransferRequest = {
    stock_item_id: item.id,
    location_id: form.location_id,
    quantity: form.quantity.trim(),
    reason: form.reason.trim() || null,
  }
  submitting.value = true
  try {
    const response = await inventoryApi.transfer(payload, gate.keyFor(payload))
    message.success(
      `已移库：源结存 ${formatQuantity(response.source.quantity, response.source.base_unit)}，目标结存 ${formatQuantity(response.target.quantity, response.target.base_unit)}`,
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
    title="移库"
    :style="{ width: 'min(600px, calc(100vw - 24px))' }"
    :mask-closable="!submitting"
  >
    <div v-if="stockItem" class="ps-stack" style="gap: 12px">
      <dl class="ps-kv">
        <dt>物料</dt>
        <dd>{{ stockItem.part_internal_code }} · {{ stockItem.part_name }}</dd>
        <dt>源批次 / 库位</dt>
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
        移库在同一事务内生成源库位转出与目标库位转入两条流水，物料总量不变；目标库位若为隔离库位将影响可用量。
      </div>
      <ErrorAlert :error="error" title="移库失败" />
      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label">目标库位（必填，仅启用库位）</label>
          <LocationSelect v-model="form.location_id" :exclude-id="stockItem.location_id" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label" for="transfer-qty">移库数量（必填）</label>
          <NInput
            :input-props="{ id: 'transfer-qty' }"
            v-model:value="form.quantity"
            :placeholder="`不超过 ${stockItem.quantity} ${stockItem.base_unit}`"
          />
        </div>
        <div class="ps-field ps-span-2">
          <label class="ps-field-label" for="transfer-reason">原因（可选）</label>
          <NInput :input-props="{ id: 'transfer-reason' }" v-model:value="form.reason" placeholder="例如 整理库位" />
        </div>
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="submitting" @click="visible = false">取消</NButton>
        <NButton type="primary" :loading="submitting" @click="submit">确认移库</NButton>
      </div>
    </div>
  </NModal>
</template>
