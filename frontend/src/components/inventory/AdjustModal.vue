<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { NAlert, NButton, NInput, NModal, useMessage } from 'naive-ui'

import { inventoryApi } from '@/api/endpoints'
import type { AdjustRequest, StockItemView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { formatQuantity } from '@/utils/format'
import { isStockRevisionConflict } from '@/utils/errors'
import { IdempotentRequest } from '@/utils/idempotency'

interface ConflictInfo {
  current_revision: number | null
  current_quantity: string | null
  base_unit: string
}

const props = defineProps<{ show: boolean; stockItem: StockItemView | null }>()
const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'done'): void
}>()

const message = useMessage()
const gate = new IdempotentRequest()
const error = ref<unknown>(null)
const submitting = ref(false)
const reloading = ref(false)
const current = ref<StockItemView | null>(null)
const conflict = ref<ConflictInfo | null>(null)
const form = reactive({ counted_quantity: '', reason: '' })

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

function reset(): void {
  current.value = props.stockItem ? { ...props.stockItem } : null
  form.counted_quantity = ''
  form.reason = ''
  error.value = null
  conflict.value = null
  gate.reset()
}

watch(
  () => [props.show, props.stockItem?.id] as const,
  ([show]) => {
    if (show) reset()
  },
)

async function reloadCurrent(): Promise<void> {
  const item = current.value
  if (!item) return
  reloading.value = true
  error.value = null
  try {
    current.value = await inventoryApi.getStock(item.id)
    conflict.value = null
    message.info('已加载最新结存，请核对数量后重新提交')
  } catch (err) {
    error.value = err
  } finally {
    reloading.value = false
  }
}

async function submit(): Promise<void> {
  error.value = null
  const item = current.value
  if (!item) return
  if (!form.counted_quantity.trim()) {
    message.warning('请填写实点数量')
    return
  }
  const payload: AdjustRequest = {
    stock_item_id: item.id,
    counted_quantity: form.counted_quantity.trim(),
    expected_revision: item.revision,
    reason: form.reason.trim() || null,
  }
  submitting.value = true
  try {
    const response = await inventoryApi.adjust(payload, gate.keyFor(payload))
    if (response.changed) {
      message.success(
        `盘点调整已记录：结存 ${formatQuantity(response.stock_item.quantity, response.stock_item.base_unit)}`,
      )
    } else {
      message.info('实点数量与当前账面一致，未生成调整流水')
    }
    gate.reset()
    visible.value = false
    emit('done')
  } catch (err) {
    if (isStockRevisionConflict(err)) {
      const details =
        err.details && typeof err.details === 'object'
          ? (err.details as Record<string, unknown>)
          : {}
      conflict.value = {
        current_revision:
          typeof details.current_revision === 'number' ? details.current_revision : null,
        current_quantity:
          typeof details.current_quantity === 'string' ? details.current_quantity : null,
        base_unit:
          typeof details.base_unit === 'string' ? details.base_unit : item.base_unit,
      }
      gate.reset()
    }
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
    title="盘点 / 差异调整"
    :style="{ width: 'min(580px, calc(100vw - 24px))' }"
    :mask-closable="!submitting"
  >
    <div v-if="current" class="ps-stack" style="gap: 12px">
      <dl class="ps-kv">
        <dt>物料</dt>
        <dd>{{ current.part_internal_code }} · {{ current.part_name }}</dd>
        <dt>批次 / 库位</dt>
        <dd>
          {{ current.lot_code }} ·
          {{ current.location_code }} {{ current.location_name }}
          <StatusTag kind="availability" :value="current.location_availability" />
        </dd>
        <dt>当前账面结存</dt>
        <dd>
          <strong>{{ formatQuantity(current.quantity, current.base_unit) }}</strong>
          <span class="ps-muted"> · revision {{ current.revision }}</span>
        </dd>
      </dl>
      <div class="ps-hint-box">
        盘点不会直接覆盖结存：系统以你加载时的 revision 作为预期版本，确认后按实点数量生成差异调整流水。若期间结存已变化，需要重新加载最新结存并再次确认。
      </div>
      <NAlert v-if="conflict" type="warning" :bordered="false" title="库存已发生变化">
        提交时的版本已过期。服务端当前记录：
        <strong v-if="conflict.current_quantity !== null">
          {{ formatQuantity(conflict.current_quantity, conflict.base_unit) }}
        </strong>
        <span v-if="conflict.current_revision !== null">（revision {{ conflict.current_revision }}）</span>。
        请加载最新结存、核对实点数量后重新提交。
        <div class="ps-actions" style="margin-top: 8px">
          <NButton size="small" :loading="reloading" @click="reloadCurrent">
            加载最新结存
          </NButton>
        </div>
      </NAlert>
      <ErrorAlert :error="error" title="盘点调整失败" />
      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label" for="adjust-qty">实点数量（必填，十进制字符串）</label>
          <NInput
            :input-props="{ id: 'adjust-qty' }"
            v-model:value="form.counted_quantity"
            :placeholder="`当前账面 ${current.quantity} ${current.base_unit}`"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label" for="adjust-reason">原因 / 说明（可选）</label>
          <NInput :input-props="{ id: 'adjust-reason' }" v-model:value="form.reason" placeholder="例如 月度盘点" />
        </div>
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="submitting" @click="visible = false">取消</NButton>
        <NButton type="primary" :loading="submitting" @click="submit">
          确认实点数量（revision {{ current.revision }}）
        </NButton>
      </div>
    </div>
  </NModal>
</template>
