<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { NButton, NSpin, NTag } from 'naive-ui'
import { RouterLink, useRouter } from 'vue-router'

import { dashboardApi } from '@/api/endpoints'
import type { DashboardView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import { formatDateTime, formatQuantity, movementTypeLabel } from '@/utils/format'

const data = ref<DashboardView | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)
const router = useRouter()

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    data.value = await dashboardApi.get()
  } catch (err) {
    error.value = err
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      title="仪表盘"
      subtitle="库存口径：可用量仅统计正常库位；实物总量包含隔离库位；不同计量单位分别统计，不相加。"
    >
      <template #extra>
        <NButton size="small" @click="router.push({ name: 'projects' })">查看项目</NButton>
        <NButton size="small" @click="router.push({ name: 'purchase' })">查看采购</NButton>
        <NButton size="small" :loading="loading" @click="load">刷新</NButton>
      </template>
    </PageHeader>

    <ErrorAlert :error="error" title="仪表盘加载失败" />
    <div v-if="error" class="ps-actions" style="margin-top: 10px">
      <NButton size="small" @click="load">重试</NButton>
    </div>

    <div v-if="loading && !data" class="ps-card ps-empty">加载中…</div>

    <template v-if="data">
      <div class="ps-grid-cards">
        <div class="ps-stat">
          <div class="ps-stat-label">启用的物料</div>
          <div class="ps-stat-value">{{ data.active_part_count }}</div>
          <div class="ps-stat-hint">
            <RouterLink class="ps-link" to="/parts">查看物料</RouterLink>
          </div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">进行中的项目</div>
          <div class="ps-stat-value">{{ data.active_project_count }}</div>
          <div class="ps-stat-hint">
            <RouterLink class="ps-link" to="/projects">查看项目</RouterLink>
          </div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">待处理 BOM 明细</div>
          <div class="ps-stat-value">{{ data.pending_bom_item_count }}</div>
          <div class="ps-stat-hint">
            未匹配、单位不兼容或精度无法表示的明细
            <RouterLink class="ps-link" to="/projects">前往项目</RouterLink>
          </div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">待处理采购申请</div>
          <div class="ps-stat-value">{{ data.open_purchase_request_count }}</div>
          <div class="ps-stat-hint">
            <RouterLink
              class="ps-link"
              :to="{ name: 'purchase', query: { tab: 'requests', state: 'open' } }"
            >
              查看采购申请
            </RouterLink>
          </div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">待收货采购订单</div>
          <div class="ps-stat-value">{{ data.awaiting_receipt_order_count }}</div>
          <div class="ps-stat-hint">
            <RouterLink
              class="ps-link"
              :to="{ name: 'purchase', query: { tab: 'orders' } }"
            >
              查看采购订单
            </RouterLink>
          </div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">启用的分类</div>
          <div class="ps-stat-value">{{ data.active_category_count }}</div>
          <div class="ps-stat-hint">
            <RouterLink class="ps-link" to="/categories">查看分类</RouterLink>
          </div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">启用的库位</div>
          <div class="ps-stat-value">{{ data.active_location_count }}</div>
          <div class="ps-stat-hint">
            <RouterLink class="ps-link" to="/locations">查看库位</RouterLink>
          </div>
        </div>
        <div class="ps-stat">
          <div class="ps-stat-label">数据生成时间</div>
          <div class="ps-stat-value" style="font-size: 16px; margin-top: 10px">
            {{ formatDateTime(data.generated_at) }}
          </div>
          <div class="ps-stat-hint">页面数据为加载时快照</div>
        </div>
      </div>

      <div class="ps-two-col" style="margin-top: 16px">
        <div class="ps-card" style="margin-top: 0">
          <div class="ps-section-title">
            <span>按计量单位汇总库存</span>
            <span class="ps-muted">不混加不同单位</span>
          </div>
          <div v-if="data.stock_by_unit.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>计量单位</th>
                  <th class="ps-num">可用量（正常库位）</th>
                  <th class="ps-num">实物总量（含隔离）</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in data.stock_by_unit" :key="row.unit">
                  <td class="ps-mono">{{ row.unit }}</td>
                  <td class="ps-num">{{ formatQuantity(row.available, row.unit) }}</td>
                  <td class="ps-num">{{ formatQuantity(row.physical, row.unit) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ps-empty">暂无库存数据</div>
        </div>
        <div class="ps-card" style="margin-top: 0">
          <div class="ps-section-title">
            <span>按计量单位汇总在途数量</span>
            <span class="ps-muted">已下单/部分收货未收数量</span>
          </div>
          <div v-if="data.in_transit_by_unit.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>计量单位</th>
                  <th class="ps-num">在途数量</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in data.in_transit_by_unit" :key="row.unit">
                  <td class="ps-mono">{{ row.unit }}</td>
                  <td class="ps-num">{{ formatQuantity(row.quantity, row.unit) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ps-empty">暂无在途数量</div>
        </div>
      </div>

      <div class="ps-two-col" style="margin-top: 16px">
        <div class="ps-card" style="margin-top: 0">
          <div class="ps-section-title">
            <span>低库存物料</span>
            <div class="ps-row">
              <RouterLink
                class="ps-link"
                :to="{ name: 'purchase', query: { tab: 'requests', source_type: 'low_stock' } }"
              >
                低库存采购申请
              </RouterLink>
              <RouterLink class="ps-link" :to="{ name: 'parts', query: { stock_status: 'low_stock' } }">
                查看全部
              </RouterLink>
            </div>
          </div>
          <div v-if="data.low_stock_items.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>物料</th>
                  <th class="ps-num">可用量</th>
                  <th class="ps-num">最低库存</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="part in data.low_stock_items" :key="part.id">
                  <td>
                    <RouterLink class="ps-link" :to="{ name: 'part-detail', params: { id: part.id } }">
                      {{ part.internal_code }}
                    </RouterLink>
                    <div class="ps-muted">{{ part.name }}</div>
                  </td>
                  <td class="ps-num">
                    {{ formatQuantity(part.available_stock, part.base_unit) }}
                    <NTag v-if="part.stock_status" size="tiny" :bordered="false" type="warning" style="margin-left: 4px">
                      低
                    </NTag>
                  </td>
                  <td class="ps-num">{{ formatQuantity(part.min_stock, part.base_unit) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ps-empty">暂无低库存物料</div>
        </div>

        <div class="ps-card" style="margin-top: 0">
          <div class="ps-section-title">
            <span>缺货物料</span>
            <RouterLink class="ps-link" :to="{ name: 'parts', query: { stock_status: 'out_of_stock' } }">
              查看全部
            </RouterLink>
          </div>
          <div v-if="data.out_of_stock_items.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>物料</th>
                  <th class="ps-num">可用量</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="part in data.out_of_stock_items" :key="part.id">
                  <td>
                    <RouterLink class="ps-link" :to="{ name: 'part-detail', params: { id: part.id } }">
                      {{ part.internal_code }}
                    </RouterLink>
                    <div class="ps-muted">{{ part.name }}</div>
                  </td>
                  <td class="ps-num">{{ formatQuantity(part.available_stock, part.base_unit) }}</td>
                  <td><StatusTag kind="stock" :value="part.stock_status" /></td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ps-empty">暂无缺货物料</div>
        </div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>待收货订单</span>
          <RouterLink
            class="ps-link"
            :to="{ name: 'purchase', query: { tab: 'orders' } }"
          >
            查看全部采购订单
          </RouterLink>
        </div>
        <div v-if="data.awaiting_receipt_orders.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>订单号</th>
                <th>供应商</th>
                <th>状态</th>
                <th class="ps-num">明细数</th>
                <th>下单时间</th>
                <th>备注</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="order in data.awaiting_receipt_orders" :key="order.id">
                <td>
                  <RouterLink
                    class="ps-link ps-mono"
                    :to="{ name: 'purchase-order-detail', params: { id: order.id } }"
                  >
                    {{ order.order_no || order.id.slice(0, 8) }}
                  </RouterLink>
                </td>
                <td>{{ order.supplier_name }}</td>
                <td><StatusTag kind="orderState" :value="order.state" /></td>
                <td class="ps-num">{{ order.item_count }}</td>
                <td class="ps-nowrap">{{ formatDateTime(order.ordered_at) }}</td>
                <td class="ps-wrap">{{ order.notes || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">暂无待收货订单</div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>最近库存操作</span>
          <RouterLink class="ps-link" :to="{ name: 'inventory', query: { tab: 'movements' } }">
            查看全部流水
          </RouterLink>
        </div>
        <div v-if="data.recent_movements.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>类型</th>
                <th>物料</th>
                <th>库位</th>
                <th class="ps-num">变动数量</th>
                <th>操作者</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="movement in data.recent_movements" :key="movement.id">
                <td class="ps-nowrap">{{ formatDateTime(movement.occurred_at) }}</td>
                <td><StatusTag kind="movement" :value="movement.type" /></td>
                <td>
                  <RouterLink class="ps-link" :to="{ name: 'part-detail', params: { id: movement.part_id } }">
                    {{ movement.part_internal_code }}
                  </RouterLink>
                  <div class="ps-muted">{{ movement.part_name }}</div>
                </td>
                <td>
                  {{ movement.location_code }}
                  <StatusTag
                    v-if="movement.location_availability === 'quarantine'"
                    kind="availability"
                    value="quarantine"
                  />
                </td>
                <td class="ps-num">
                  {{ formatQuantity(movement.delta_qty, movement.base_unit) }}
                </td>
                <td>{{ movement.actor_username ?? '系统' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">暂无库存流水</div>
      </div>
    </template>

    <div v-if="loading && data" class="ps-muted" style="margin-top: 10px">
      <NSpin size="small" /> 正在刷新…
    </div>
  </div>
</template>
