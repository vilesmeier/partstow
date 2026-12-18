<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NAlert, NButton, useDialog, useMessage } from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { purchaseOrdersApi } from '@/api/endpoints'
import type { PurchaseOrderDetail, PurchaseReceiptResult } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import PurchaseAdjustModal from '@/components/purchase/PurchaseAdjustModal.vue'
import PurchaseOrderFormModal from '@/components/purchase/PurchaseOrderFormModal.vue'
import PurchaseReceiptModal from '@/components/purchase/PurchaseReceiptModal.vue'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime, formatQuantity, receiptDispositionLabel } from '@/utils/format'
import { purchaseOrderCanCancel, purchaseOrderIsReceivable } from '@/utils/workflow'

const route = useRoute()
const router = useRouter()
const dialog = useDialog()
const message = useMessage()
const auth = useAuthStore()

const canWrite = computed(() => auth.hasPermission('purchase.write'))
const orderId = computed(() => String(route.params.id ?? ''))
const order = ref<PurchaseOrderDetail | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)
const actionError = ref<unknown>(null)
const busy = ref(false)
const lastReceipt = ref<PurchaseReceiptResult | null>(null)

const editOpen = ref(false)
const adjustOpen = ref(false)
const receiptOpen = ref(false)

const canCancel = computed(() =>
  order.value ? purchaseOrderCanCancel(order.value) : false,
)
const canAdjust = computed(
  () =>
    order.value?.state === 'ordered' || order.value?.state === 'partially_received',
)
const canReceive = computed(() =>
  order.value ? purchaseOrderIsReceivable(order.value.state) : false,
)

const stateHint = computed(() => {
  const state = order.value?.state
  if (state === 'draft') {
    return '草稿订单可编辑供应商、订单号、备注和明细；确认后进入“已下单”并计入在途数量。'
  }
  if (state === 'ordered') {
    return '已下单：数量不能直接编辑，只能通过需填写原因的审计调整、未收货前取消订单或继续收货处理。'
  }
  if (state === 'partially_received') {
    return '部分收货：可继续分批收货；如不再收剩余数量，可执行“关闭剩余数量”（订单变为部分关闭）。'
  }
  if (state === 'received') return '已收货：全部订购数量已完成有效收货，订单只读。'
  if (state === 'cancelled') return '已取消：订单及其明细为只读。'
  if (state === 'closed_partial') {
    return '部分关闭：未收的剩余数量已取消，订单只读；已收货数量保留。'
  }
  return ''
})

async function loadOrder(): Promise<void> {
  loading.value = true
  error.value = null
  actionError.value = null
  try {
    order.value = await purchaseOrdersApi.get(orderId.value)
    lastReceipt.value = null
  } catch (err) {
    error.value = err
    order.value = null
  } finally {
    loading.value = false
  }
}

async function runAction(
  action: () => Promise<PurchaseOrderDetail>,
  successMessage: string,
): Promise<void> {
  actionError.value = null
  busy.value = true
  try {
    order.value = await action()
    message.success(successMessage)
  } catch (err) {
    actionError.value = err
  } finally {
    busy.value = false
  }
}

function onOrderSaved(saved: PurchaseOrderDetail): void {
  order.value = saved
  editOpen.value = false
}

function confirmOrder(): void {
  const current = order.value
  if (!current) return
  dialog.success({
    title: '确认采购订单',
    content:
      '确认后订单进入“已下单”状态并计入在途数量，订单数量不能直接编辑；如需修改数量只能使用带原因的审计调整。',
    positiveText: '确认下单',
    negativeText: '取消',
    onPositiveClick: () =>
      runAction(
        () => purchaseOrdersApi.confirm(current.id),
        '订单已确认并进入已下单状态',
      ),
  })
}

function cancelOrder(): void {
  const current = order.value
  if (!current) return
  dialog.warning({
    title: '取消采购订单',
    content:
      '取消后订单状态变为已取消，未收数量全部取消，订单只读。只有尚未产生任何有效收货的草稿或已下单订单可以取消。',
    positiveText: '取消订单',
    negativeText: '返回',
    onPositiveClick: () =>
      runAction(() => purchaseOrdersApi.cancel(current.id), '采购订单已取消'),
  })
}

function closeOrder(): void {
  const current = order.value
  if (!current) return
  dialog.warning({
    title: '关闭部分收货订单的剩余数量',
    content:
      '将把每个明细尚未收货的数量全部取消，订单状态变为“部分关闭”。已收货数量与库存保持不变，之后不能再收货。确定继续吗？',
    positiveText: '关闭剩余数量',
    negativeText: '取消',
    onPositiveClick: () =>
      runAction(
        () => purchaseOrdersApi.close(current.id),
        '订单剩余数量已关闭（部分关闭）',
      ),
  })
}

function openAdjust(): void {
  adjustOpen.value = true
}

function onAdjusted(saved: PurchaseOrderDetail): void {
  order.value = saved
  adjustOpen.value = false
}

function openReceipt(): void {
  receiptOpen.value = true
}

function onReceiptDone(result: PurchaseReceiptResult): void {
  order.value = result.order
  lastReceipt.value = result
  receiptOpen.value = false
}

function dismissReceiptResult(): void {
  lastReceipt.value = null
}

watch(orderId, () => {
  void loadOrder()
})

onMounted(() => {
  void loadOrder()
})
</script>

<template>
  <div>
    <PageHeader
      :title="order ? `采购订单 ${order.order_no || order.id.slice(0, 8)}` : '采购订单'"
      :subtitle="order ? `供应商 ${order.supplier_name} · ${order.item_count} 条明细` : '加载中…'"
    >
      <template #extra>
        <NButton
          size="small"
          @click="router.push({ name: 'purchase', query: { tab: 'orders' } })"
        >
          返回采购订单
        </NButton>
        <StatusTag v-if="order" kind="orderState" :value="order.state" />
        <NButton
          v-if="canWrite && order && order.state === 'draft'"
          size="small"
          type="primary"
          @click="editOpen = true"
        >
          编辑草稿
        </NButton>
        <NButton
          v-if="canWrite && order && order.state === 'draft'"
          size="small"
          type="primary"
          :loading="busy"
          @click="confirmOrder"
        >
          确认下单
        </NButton>
        <NButton
          v-if="canWrite && order && canReceive"
          size="small"
          type="primary"
          @click="openReceipt"
        >
          确认收货
        </NButton>
        <NButton
          v-if="canWrite && order && canAdjust"
          size="small"
          secondary
          @click="openAdjust"
        >
          调整数量
        </NButton>
        <NButton
          v-if="canWrite && order && order.state === 'partially_received'"
          size="small"
          secondary
          type="warning"
          @click="closeOrder"
        >
          关闭剩余数量
        </NButton>
        <NButton
          v-if="canWrite && order && canCancel"
          size="small"
          secondary
          type="error"
          @click="cancelOrder"
        >
          取消订单
        </NButton>
        <NButton size="small" :loading="loading" @click="loadOrder">刷新</NButton>
      </template>
    </PageHeader>

    <ErrorAlert :error="error" title="采购订单加载失败" />
    <div v-if="error" class="ps-actions" style="margin-top: 10px">
      <NButton size="small" @click="loadOrder">重试</NButton>
    </div>
    <div v-if="loading && !order" class="ps-card ps-empty">加载中…</div>

    <template v-if="order">
      <div v-if="actionError" style="margin-bottom: 12px">
        <ErrorAlert :error="actionError" title="订单操作失败" />
      </div>
      <div v-if="!canWrite" class="ps-hint-box" style="margin-bottom: 12px">
        当前账号没有采购写权限（purchase.write），仅可查看订单、明细、来源分配与收货记录。
      </div>
      <NAlert
        v-if="lastReceipt"
        type="success"
        :bordered="false"
        title="收货已确认"
        style="margin-bottom: 12px"
      >
        <div>
          收货单 {{ lastReceipt.receipt.id.slice(0, 8) }}… 已确认，订单当前状态：
          {{ lastReceipt.order.state }}。本次收货行：
        </div>
        <ul style="margin: 6px 0 0; padding-left: 18px">
          <li v-for="item in lastReceipt.receipt.items" :key="item.id">
            {{ item.part_internal_code }} · {{ receiptDispositionLabel(item.disposition) }} ·
            {{ formatQuantity(item.quantity, item.unit) }}
            <template v-if="item.lot_code">· 批次 {{ item.lot_code }}</template>
            <template v-if="item.location_code">· 库位 {{ item.location_code }}</template>
            <template v-if="item.reason">· {{ item.reason }}</template>
          </li>
        </ul>
        <NButton size="tiny" style="margin-top: 8px" @click="dismissReceiptResult">
          收起
        </NButton>
      </NAlert>
      <div class="ps-hint-box" style="margin-bottom: 12px">{{ stateHint }}</div>

      <div class="ps-card">
        <div class="ps-section-title"><span>订单信息</span></div>
        <dl class="ps-kv">
          <dt>订单号</dt>
          <dd class="ps-mono">{{ order.order_no || '—' }}</dd>
          <dt>供应商</dt>
          <dd>{{ order.supplier_name }}</dd>
          <dt>状态</dt>
          <dd><StatusTag kind="orderState" :value="order.state" /></dd>
          <dt>下单时间</dt>
          <dd>{{ formatDateTime(order.ordered_at) }}</dd>
          <dt>关闭 / 取消时间</dt>
          <dd>{{ formatDateTime(order.closed_at) }} / {{ formatDateTime(order.cancelled_at) }}</dd>
          <dt>创建 / 更新时间</dt>
          <dd>{{ formatDateTime(order.created_at) }} / {{ formatDateTime(order.updated_at) }}</dd>
          <dt>备注</dt>
          <dd style="white-space: pre-wrap">{{ order.notes || '—' }}</dd>
        </dl>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>订单明细（{{ order.items.length }}）</span>
          <span class="ps-muted">数量口径：订购 / 已收 / 已取消 / 待收</span>
        </div>
        <div v-if="order.items.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>物料</th>
                <th>供应商渠道 / 链接</th>
                <th class="ps-num">数量</th>
                <th>来源申请分配</th>
                <th>更新时间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in order.items" :key="item.id">
                <td class="ps-wrap">
                  <RouterLink
                    class="ps-link ps-mono"
                    :to="{ name: 'part-detail', params: { id: item.part_id } }"
                  >
                    {{ item.part_internal_code }}
                  </RouterLink>
                  <div>{{ item.part_name }}</div>
                  <div class="ps-muted">
                    {{ item.part_manufacturer_name ?? '—' }} / {{ item.part_mpn ?? '—' }} /
                    {{ item.part_package ?? '—' }}
                  </div>
                </td>
                <td class="ps-wrap">
                  <div class="ps-mono">{{ item.supplier_sku ?? '未指定渠道' }}</div>
                  <a
                    v-if="item.url"
                    class="ps-link"
                    :href="item.url"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {{ item.url }}
                  </a>
                  <span v-else class="ps-muted">无链接</span>
                </td>
                <td class="ps-num">
                  <div>订购 {{ formatQuantity(item.qty_ordered, item.part_base_unit) }}</div>
                  <div class="ps-muted">
                    已收 {{ formatQuantity(item.qty_received, item.part_base_unit) }}
                  </div>
                  <div class="ps-muted">
                    取消 {{ formatQuantity(item.qty_cancelled, item.part_base_unit) }}
                  </div>
                  <div class="ps-muted">
                    待收 {{ formatQuantity(item.qty_pending, item.part_base_unit) }}
                  </div>
                </td>
                <td class="ps-wrap">
                  <template v-if="item.allocations.length">
                    <div
                      v-for="allocation in item.allocations"
                      :key="allocation.id"
                      class="ps-row"
                      style="margin-bottom: 4px"
                    >
                      <StatusTag kind="requestSource" :value="allocation.source_type" />
                      <span>
                        {{ formatQuantity(allocation.allocated_qty, item.part_base_unit) }}
                      </span>
                      <span class="ps-muted">
                        {{ allocation.project_code ?? '无项目' }}
                        <template v-if="allocation.bom_version">
                          / {{ allocation.bom_version }}
                        </template>
                      </span>
                      <RouterLink
                        class="ps-link ps-mono"
                        :to="{
                          name: 'purchase',
                          query: { tab: 'requests', request_id: allocation.purchase_request_id },
                        }"
                      >
                        申请 {{ allocation.purchase_request_id.slice(0, 8) }}
                      </RouterLink>
                    </div>
                  </template>
                  <span v-else class="ps-muted">无来源申请（手工订单）</span>
                </td>
                <td class="ps-nowrap ps-muted">
                  <div>创建 {{ formatDateTime(item.created_at) }}</div>
                  <div>更新 {{ formatDateTime(item.updated_at) }}</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">该订单没有明细</div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>收货记录（{{ order.receipts.length }}）</span>
          <span class="ps-muted">已确认收货记录不可修改或删除</span>
        </div>
        <div v-if="order.receipts.length" class="ps-stack" style="gap: 12px">
          <div
            v-for="receipt in [...order.receipts].reverse()"
            :key="receipt.id"
            class="ps-subcard"
          >
            <div class="ps-row" style="justify-content: space-between">
              <div>
                <span class="ps-mono">收货单 {{ receipt.id.slice(0, 8) }}…</span>
                <span class="ps-muted" style="margin-left: 8px">
                  {{ receipt.confirmed_by_username || '—' }} ·
                  {{ formatDateTime(receipt.confirmed_at) }}
                </span>
              </div>
              <span class="ps-muted">{{ receipt.items.length }} 行</span>
            </div>
            <div v-if="receipt.notes" class="ps-muted" style="margin-top: 4px">
              备注：{{ receipt.notes }}
            </div>
            <div class="ps-table-wrap" style="margin-top: 8px">
              <table class="ps-table">
                <thead>
                  <tr>
                    <th>物料</th>
                    <th>处置</th>
                    <th class="ps-num">数量</th>
                    <th>库位 / 批次</th>
                    <th>原因 / 备注</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in receipt.items" :key="item.id">
                    <td class="ps-wrap">
                      <span class="ps-mono">{{ item.part_internal_code }}</span>
                      <div>{{ item.part_name }}</div>
                    </td>
                    <td><StatusTag kind="receiptDisposition" :value="item.disposition" /></td>
                    <td class="ps-num">{{ formatQuantity(item.quantity, item.unit) }}</td>
                    <td class="ps-wrap">
                      <template v-if="item.location_id">
                        {{ item.location_code }} {{ item.location_name }}
                      </template>
                      <span v-else class="ps-muted">不改变库存</span>
                      <div v-if="item.lot_code" class="ps-muted ps-mono">
                        批次 {{ item.lot_code }}
                      </div>
                    </td>
                    <td class="ps-wrap">{{ item.reason || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
        <div v-else class="ps-empty">暂无收货记录</div>
      </div>
    </template>

    <PurchaseOrderFormModal
      v-model:show="editOpen"
      :order="order"
      @saved="onOrderSaved"
    />
    <PurchaseAdjustModal
      v-if="order"
      v-model:show="adjustOpen"
      :order="order"
      @done="onAdjusted"
    />
    <PurchaseReceiptModal
      v-if="order"
      v-model:show="receiptOpen"
      :order="order"
      @done="onReceiptDone"
    />
  </div>
</template>
