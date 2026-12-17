<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { NAlert, NButton, NInput, NModal, useMessage } from 'naive-ui'

import { inventoryApi } from '@/api/endpoints'
import type { MovementView, ReverseRequest } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { formatDateTime, formatQuantity } from '@/utils/format'
import { IdempotentRequest } from '@/utils/idempotency'

const props = defineProps<{ show: boolean; movement: MovementView | null }>()
const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'done'): void
}>()

const message = useMessage()
const gate = new IdempotentRequest()
const error = ref<unknown>(null)
const submitting = ref(false)
const form = reactive({ reason: '' })

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

const isReversal = computed(() => props.movement?.type === 'reversal')

function reset(): void {
  form.reason = ''
  error.value = null
  gate.reset()
}

watch(
  () => [props.show, props.movement?.id] as const,
  ([show]) => {
    if (show) reset()
  },
)

async function submit(): Promise<void> {
  error.value = null
  const movement = props.movement
  if (!movement) return
  if (!form.reason.trim()) {
    message.warning('请填写冲销原因')
    return
  }
  const payload: ReverseRequest = {
    movement_id: movement.id,
    reason: form.reason.trim(),
  }
  submitting.value = true
  try {
    const response = await inventoryApi.reverse(payload, gate.keyFor(payload))
    message.success(`已生成 ${response.movements.length} 条冲销流水`)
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
    title="冲销库存流水"
    :style="{ width: 'min(600px, calc(100vw - 24px))' }"
    :mask-closable="!submitting"
  >
    <div v-if="movement" class="ps-stack" style="gap: 12px">
      <NAlert v-if="isReversal" type="error" :bordered="false">
        冲销流水不能再次冲销。
      </NAlert>
      <dl class="ps-kv">
        <dt>流水类型</dt>
        <dd><StatusTag kind="movement" :value="movement.type" /></dd>
        <dt>物料</dt>
        <dd>{{ movement.part_internal_code }} · {{ movement.part_name }}</dd>
        <dt>批次 / 库位</dt>
        <dd>
          {{ movement.lot_code }} · {{ movement.location_code }} {{ movement.location_name }}
          <StatusTag kind="availability" :value="movement.location_availability" />
        </dd>
        <dt>数量变化</dt>
        <dd>
          {{ formatQuantity(movement.before_qty, movement.base_unit) }} →
          {{ formatQuantity(movement.after_qty, movement.base_unit) }}
          <span class="ps-muted">（{{ formatQuantity(movement.delta_qty, movement.base_unit) }}）</span>
        </dd>
        <dt>发生时间 / 操作者</dt>
        <dd>
          {{ formatDateTime(movement.occurred_at) }} · {{ movement.actor_username ?? '系统' }}
        </dd>
        <dt>原原因</dt>
        <dd>{{ movement.reason || '—' }}</dd>
        <dt>业务分组</dt>
        <dd class="ps-mono">{{ movement.group_id }}</dd>
      </dl>
      <div class="ps-hint-box">
        冲销会为同一业务分组生成反向流水（例如移库会同时回转源库位与目标库位），不会改写原流水。若剩余库存不足以回转，
        服务端会拒绝并说明原因。
      </div>
      <ErrorAlert :error="error" title="冲销失败" />
      <div class="ps-field">
        <label class="ps-field-label" for="reverse-reason">冲销原因（必填）</label>
        <NInput
          :input-props="{ id: 'reverse-reason' }"
          v-model:value="form.reason"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 4 }"
          placeholder="说明为什么冲销这笔流水"
        />
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="submitting" @click="visible = false">取消</NButton>
        <NButton
          type="primary"
          :loading="submitting"
          :disabled="isReversal"
          @click="submit"
        >
          确认冲销
        </NButton>
      </div>
    </div>
  </NModal>
</template>
