<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { NButton, NDatePicker, NInput, NModal, useMessage } from 'naive-ui'

import { inventoryApi } from '@/api/endpoints'
import type { ReceiveRequest } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import LocationSelect from '@/components/LocationSelect.vue'
import PartSelect from '@/components/PartSelect.vue'
import { dateStringFromMs, formatQuantity, isoFromMs } from '@/utils/format'
import { IdempotentRequest } from '@/utils/idempotency'

const props = defineProps<{ show: boolean }>()
const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'done'): void
}>()

const message = useMessage()
const gate = new IdempotentRequest()
const error = ref<unknown>(null)
const submitting = ref(false)

const form = reactive({
  part_id: null as string | null,
  location_id: null as string | null,
  lot_code: '',
  quantity: '',
  external_lot: '',
  source: '',
  received_at: null as number | null,
  mfg_date: null as number | null,
  expiry_date: null as number | null,
  note: '',
  reason: '',
})

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

function reset(): void {
  form.part_id = null
  form.location_id = null
  form.lot_code = ''
  form.quantity = ''
  form.external_lot = ''
  form.source = ''
  form.received_at = null
  form.mfg_date = null
  form.expiry_date = null
  form.note = ''
  form.reason = ''
  error.value = null
  gate.reset()
}

watch(
  () => props.show,
  (show) => {
    if (show) reset()
  },
)

async function submit(): Promise<void> {
  error.value = null
  if (!form.part_id) {
    message.warning('请选择入货物料')
    return
  }
  if (!form.location_id) {
    message.warning('请选择入库库位')
    return
  }
  if (!form.lot_code.trim()) {
    message.warning('请填写内部批号')
    return
  }
  if (!form.quantity.trim()) {
    message.warning('请填写入库数量')
    return
  }
  const payload: ReceiveRequest = {
    part_id: form.part_id,
    location_id: form.location_id,
    lot_code: form.lot_code.trim(),
    quantity: form.quantity.trim(),
    external_lot: form.external_lot.trim() || null,
    source: form.source.trim() || null,
    received_at: isoFromMs(form.received_at),
    mfg_date: dateStringFromMs(form.mfg_date),
    expiry_date: dateStringFromMs(form.expiry_date),
    note: form.note.trim() || null,
    reason: form.reason.trim() || null,
  }
  submitting.value = true
  try {
    const response = await inventoryApi.receive(payload, gate.keyFor(payload))
    message.success(
      `已入库，当前结存 ${formatQuantity(response.stock_item.quantity, response.stock_item.base_unit)}（revision ${response.stock_item.revision}）`,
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
    title="手工入库"
    :style="{ width: 'min(680px, calc(100vw - 24px))' }"
    :mask-closable="!submitting"
  >
    <div class="ps-stack" style="gap: 12px">
      <div class="ps-hint-box">
        入库会生成批次与库存流水；若相同物料、批次、库位已存在结存则累加数量。每次提交都会携带幂等键，重试同一表单不会重复入库。
      </div>
      <ErrorAlert :error="error" title="入库失败" />
      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label">物料（必填，仅启用物料）</label>
          <PartSelect v-model="form.part_id" status="active" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">库位（必填，仅启用库位）</label>
          <LocationSelect v-model="form.location_id" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label" for="receive-lot">内部批号（必填）</label>
          <NInput :input-props="{ id: 'receive-lot' }" v-model:value="form.lot_code" placeholder="例如 LOT-2026-01" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label" for="receive-qty">数量（十进制字符串，必填）</label>
          <NInput
            :input-props="{ id: 'receive-qty' }"
            v-model:value="form.quantity"
            placeholder="例如 20 或 1.5"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label" for="receive-ext">外部批号（可选）</label>
          <NInput :input-props="{ id: 'receive-ext' }" v-model:value="form.external_lot" placeholder="供应商批号" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label" for="receive-source">来源（可选）</label>
          <NInput :input-props="{ id: 'receive-source' }" v-model:value="form.source" placeholder="例如 手工入库、采购" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">入库时间（可选，留空为当前时间）</label>
          <NDatePicker
            v-model:value="form.received_at"
            type="datetime"
            clearable
            style="width: 100%"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">生产日期（可选）</label>
          <NDatePicker v-model:value="form.mfg_date" type="date" clearable style="width: 100%" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">有效期（可选）</label>
          <NDatePicker
            v-model:value="form.expiry_date"
            type="date"
            clearable
            style="width: 100%"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label" for="receive-reason">原因 / 说明（可选）</label>
          <NInput :input-props="{ id: 'receive-reason' }" v-model:value="form.reason" placeholder="流水记录原因" />
        </div>
        <div class="ps-field ps-span-2">
          <label class="ps-field-label" for="receive-note">批次备注（可选）</label>
          <NInput :input-props="{ id: 'receive-note' }" v-model:value="form.note" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" />
        </div>
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="submitting" @click="visible = false">取消</NButton>
        <NButton type="primary" :loading="submitting" @click="submit">确认入库</NButton>
      </div>
    </div>
  </NModal>
</template>
