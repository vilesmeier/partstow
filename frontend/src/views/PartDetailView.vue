<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NAlert, NButton, NModal, NPagination, NTag, useDialog, useMessage } from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { inventoryApi, partsApi } from '@/api/endpoints'
import type {
  ExternalCandidate,
  MovementView,
  PartDetail,
  PartParameterValueView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import AlternativePartsPanel from '@/components/part/AlternativePartsPanel.vue'
import AttachmentPanel from '@/components/part/AttachmentPanel.vue'
import DatasheetAiPanel from '@/components/part/DatasheetAiPanel.vue'
import SupplierPartsPanel from '@/components/part/SupplierPartsPanel.vue'
import ExternalCandidateSearch from '@/components/external/ExternalCandidateSearch.vue'
import ExternalCompareModal from '@/components/external/ExternalCompareModal.vue'
import { useAuthStore } from '@/stores/auth'
import { useMetaStore } from '@/stores/meta'
import {
  formatDateTime,
  formatQuantity,
  parameterTypeLabel,
} from '@/utils/format'

const route = useRoute()
const router = useRouter()
const dialog = useDialog()
const message = useMessage()
const auth = useAuthStore()
const meta = useMetaStore()

const partId = computed(() => String(route.params.id ?? ''))
const part = ref<PartDetail | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)
const actionError = ref<unknown>(null)
const canEdit = computed(() => auth.hasPermission('material.edit'))

const externalSearchOpen = ref(false)
const externalCandidate = ref<ExternalCandidate | null>(null)
const compareOpen = ref(false)
const attachmentRefreshKey = ref(0)

const issueMovements = ref<MovementView[]>([])
const issueTotal = ref(0)
const issuePage = ref(1)
const issuePageSize = 5
const issueLoading = ref(false)
const issueError = ref<unknown>(null)

function parameterValue(param: PartParameterValueView): string {
  if (param.value === null || param.value === undefined) return '未设置'
  if (param.data_type === 'boolean') return param.value ? '是' : '否'
  if (param.data_type === 'number') {
    return formatQuantity(String(param.value), param.value_unit ?? param.base_unit)
  }
  return String(param.value)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  actionError.value = null
  try {
    part.value = await partsApi.get(partId.value)
  } catch (err) {
    error.value = err
    part.value = null
  } finally {
    loading.value = false
  }
}

async function loadIssueHistory(nextPage = issuePage.value): Promise<void> {
  issueLoading.value = true
  issueError.value = null
  try {
    const result = await inventoryApi.listMovements({
      part_id: partId.value,
      type: 'issue',
      page: nextPage,
      page_size: issuePageSize,
      sort: '-occurred_at',
    })
    issueMovements.value = result.items
    issueTotal.value = result.total
    issuePage.value = result.page
  } catch (err) {
    issueError.value = err
    issueMovements.value = []
    issueTotal.value = 0
  } finally {
    issueLoading.value = false
  }
}

function onIssuePage(next: number): void {
  void loadIssueHistory(next)
}

function openExternalSearch(): void {
  externalSearchOpen.value = true
}

function onExternalCandidateSelected(candidate: ExternalCandidate): void {
  externalCandidate.value = candidate
  externalSearchOpen.value = false
  compareOpen.value = true
}

function onExternalApplied(updated: PartDetail): void {
  part.value = updated
  compareOpen.value = false
}

function onDatasheetApplied(updated: PartDetail): void {
  part.value = updated
}

function onLinksUpdated(): void {
  attachmentRefreshKey.value += 1
}

function externalUrl(value: string | null): string | null {
  if (!value) return null
  return /^https?:\/\//i.test(value) ? value : null
}

function confirmArchive(): void {
  const current = part.value
  if (!current) return
  const archiving = current.status !== 'archived'
  dialog.warning({
    title: archiving ? '归档物料' : '恢复物料',
    content: archiving
      ? '归档后物料将从默认列表隐藏，库存与历史流水保留。之后可以恢复。'
      : '恢复后物料将重新出现在列表中。',
    positiveText: archiving ? '归档' : '恢复',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        part.value = archiving
          ? await partsApi.archive(current.id, current.revision)
          : await partsApi.unarchive(current.id, current.revision)
        message.success(archiving ? '物料已归档' : '物料已恢复')
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

function confirmDelete(): void {
  const current = part.value
  if (!current) return
  dialog.warning({
    title: '删除物料',
    content:
      '仅当物料没有任何库存、流水、附件等历史引用时才能删除。删除后无法恢复，确定继续吗？有历史引用的物料请使用归档。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        await partsApi.remove(current.id)
        message.success('物料已删除')
        await router.push({ name: 'parts' })
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

watch(partId, () => {
  void load()
  void loadIssueHistory(1)
})

onMounted(() => {
  void meta.ensureLoaded()
  void load()
  void loadIssueHistory(1)
})
</script>

<template>
  <div>
    <PageHeader
      :title="part ? part.internal_code : '物料详情'"
      :subtitle="part ? part.name : '加载中…'"
    >
      <template #extra>
        <NButton size="small" @click="router.push({ name: 'parts' })">返回列表</NButton>
        <StatusTag v-if="part" kind="part" :value="part.status" />
        <NButton
          v-if="canEdit && part"
          size="small"
          type="primary"
          @click="router.push({ name: 'part-edit', params: { id: part.id } })"
        >
          编辑
        </NButton>
        <NButton
          v-if="part"
          size="small"
          @click="router.push({ name: 'compare', query: { parts: part.id } })"
        >
          加入比较
        </NButton>
        <NButton
          v-if="canEdit && part && part.status !== 'archived'"
          size="small"
          @click="openExternalSearch"
        >
          外部信息更新
        </NButton>
        <NButton v-if="canEdit && part" size="small" @click="confirmArchive">
          {{ part.status === 'archived' ? '恢复' : '归档' }}
        </NButton>
        <NButton v-if="canEdit && part" size="small" secondary type="error" @click="confirmDelete">
          删除
        </NButton>
      </template>
    </PageHeader>

    <ErrorAlert :error="error" title="物料加载失败" />
    <div v-if="error" style="margin-top: 10px">
      <NButton size="small" @click="load">重试</NButton>
    </div>

    <div v-if="loading && !part" class="ps-card ps-empty">加载中…</div>

    <template v-if="part">
      <div v-if="actionError" style="margin-bottom: 12px">
        <ErrorAlert :error="actionError" title="操作失败" />
      </div>

      <NAlert
        v-if="part.duplicate_candidates.length"
        type="warning"
        :bordered="false"
        title="发现同制造商同型号的候选物料"
        style="margin-bottom: 12px"
      >
        <div
          v-for="candidate in part.duplicate_candidates"
          :key="candidate.id"
          class="ps-row"
          style="justify-content: flex-start"
        >
          <RouterLink class="ps-link ps-mono" :to="{ name: 'part-detail', params: { id: candidate.id } }">
            {{ candidate.internal_code }}
          </RouterLink>
          <span>{{ candidate.name }}</span>
          <span class="ps-muted">
            {{ candidate.manufacturer_name ?? '无制造商' }} / {{ candidate.mpn ?? '—' }}
          </span>
          <StatusTag kind="part" :value="candidate.status" />
        </div>
        <div class="ps-muted" style="margin-top: 4px">系统不会自动合并候选物料，请人工确认。</div>
      </NAlert>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>基本信息</span>
          <RouterLink
            class="ps-link"
            :to="{ name: 'inventory', query: { tab: 'stock', part_id: part.id } }"
          >
            查看该物料的库存结存
          </RouterLink>
        </div>
        <dl class="ps-kv">
          <dt>名称</dt>
          <dd>{{ part.name }}</dd>
          <dt>内部编号</dt>
          <dd class="ps-mono">{{ part.internal_code }}</dd>
          <dt>分类</dt>
          <dd>{{ part.category_path.join(' / ') }}（{{ part.category_name }}）</dd>
          <dt>制造商</dt>
          <dd>{{ part.manufacturer_name ?? '—' }}</dd>
          <dt>制造商型号（MPN）</dt>
          <dd class="ps-mono">{{ part.mpn ?? '—' }}</dd>
          <dt>封装</dt>
          <dd>{{ part.package ?? '—' }}</dd>
          <dt>计量单位</dt>
          <dd>
            <span class="ps-mono">{{ part.base_unit }}</span>
            <span class="ps-muted">（数量小数位：{{ part.quantity_scale }}）</span>
          </dd>
          <dt>最低库存</dt>
          <dd>{{ formatQuantity(part.min_stock, part.base_unit) }}</dd>
          <dt>可用库存</dt>
          <dd>{{ formatQuantity(part.available_stock, part.base_unit) }}</dd>
          <dt>实物库存（含隔离）</dt>
          <dd>{{ formatQuantity(part.physical_stock, part.base_unit) }}</dd>
          <dt>在途数量（已下单未收）</dt>
          <dd>{{ formatQuantity(part.in_transit, part.base_unit) }}</dd>
          <dt>库存状态</dt>
          <dd><StatusTag kind="stock" :value="part.stock_status" /></dd>
          <dt>标签</dt>
          <dd>
            <div v-if="part.tags.length" class="ps-tag-list">
              <NTag v-for="tag in part.tags" :key="tag" size="small" :bordered="false">
                {{ tag }}
              </NTag>
            </div>
            <span v-else class="ps-muted">—</span>
          </dd>
          <dt>档案状态</dt>
          <dd><StatusTag kind="part" :value="part.status" /></dd>
          <dt>创建时间</dt>
          <dd>{{ formatDateTime(part.created_at) }}</dd>
          <dt>更新时间</dt>
          <dd>{{ formatDateTime(part.updated_at) }}</dd>
          <dt>描述</dt>
          <dd style="white-space: pre-wrap">{{ part.description || '—' }}</dd>
        </dl>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>技术参数</span>
          <span class="ps-muted">{{ part.parameters.length }} 项（按当前分类模板）</span>
        </div>
        <div v-if="part.parameters.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>参数</th>
                <th>值</th>
                <th>类型</th>
                <th>必填</th>
                <th>来源分类</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="param in part.parameters" :key="param.definition_id">
                <td>
                  <div>{{ param.label }}</div>
                  <div class="ps-muted ps-mono">{{ param.key }}</div>
                </td>
                <td class="ps-wrap">{{ parameterValue(param) }}</td>
                <td>{{ parameterTypeLabel(param.data_type) }}</td>
                <td>{{ param.required ? '是' : '否' }}</td>
                <td>
                  {{ param.source_category_name }}
                  <span v-if="param.inherited" class="ps-muted">（继承）</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">该分类及其上级分类未定义参数模板</div>
      </div>

      <DatasheetAiPanel
        v-if="canEdit"
        :part-id="part.id"
        :revision="part.revision"
        @applied="onDatasheetApplied"
      />

      <div class="ps-card">
        <div class="ps-section-title">
          <span>项目与 BOM 引用</span>
          <span class="ps-muted">{{ part.project_references.length }} 条</span>
        </div>
        <div v-if="part.project_references.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>项目</th>
                <th>BOM / 版本</th>
                <th>版本状态</th>
                <th>位号</th>
                <th class="ps-num">单板数量</th>
                <th class="ps-num">排序</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="ref in part.project_references" :key="`${ref.bom_version_id}-${ref.bom_item_id}`">
                <td>
                  <RouterLink
                    class="ps-link ps-mono"
                    :to="{ name: 'project-detail', params: { id: ref.project_id } }"
                  >
                    {{ ref.project_code }}
                  </RouterLink>
                  <div class="ps-muted">{{ ref.project_name }}</div>
                </td>
                <td>
                  <RouterLink
                    class="ps-link"
                    :to="{
                      name: 'bom-detail',
                      params: { id: ref.bom_id },
                      query: { version: ref.bom_version_id },
                    }"
                  >
                    {{ ref.bom_code }} · {{ ref.bom_name }} / {{ ref.version }}
                  </RouterLink>
                </td>
                <td><StatusTag kind="bomVersion" :value="ref.state" /></td>
                <td class="ps-wrap">{{ ref.designators || '—' }}</td>
                <td class="ps-num">{{ formatQuantity(ref.quantity, ref.unit) }}</td>
                <td class="ps-num">{{ ref.sort_order }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">该物料尚未被任何 BOM 引用</div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>采购历史</span>
          <RouterLink
            class="ps-link"
            :to="{ name: 'purchase', query: { tab: 'orders', part_id: part.id } }"
          >
            查看该物料的采购订单
          </RouterLink>
        </div>
        <div v-if="part.purchase_history.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>订单</th>
                <th>供应商 / 渠道</th>
                <th>订单状态</th>
                <th class="ps-num">订购</th>
                <th class="ps-num">已收</th>
                <th class="ps-num">取消</th>
                <th class="ps-num">待收</th>
                <th>日期</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in part.purchase_history" :key="row.item_id">
                <td>
                  <RouterLink
                    class="ps-link ps-mono"
                    :to="{ name: 'purchase-order-detail', params: { id: row.order_id } }"
                  >
                    {{ row.order_no || row.order_id.slice(0, 8) }}
                  </RouterLink>
                  <div class="ps-muted">创建 {{ formatDateTime(row.created_at) }}</div>
                </td>
                <td class="ps-wrap">
                  {{ row.supplier_name }}
                  <div class="ps-muted ps-mono">{{ row.supplier_sku ?? '无渠道 SKU' }}</div>
                </td>
                <td><StatusTag kind="orderState" :value="row.order_state" /></td>
                <td class="ps-num">{{ formatQuantity(row.qty_ordered, row.unit) }}</td>
                <td class="ps-num">{{ formatQuantity(row.qty_received, row.unit) }}</td>
                <td class="ps-num">{{ formatQuantity(row.qty_cancelled, row.unit) }}</td>
                <td class="ps-num">{{ formatQuantity(row.qty_pending, row.unit) }}</td>
                <td class="ps-nowrap ps-muted">
                  <div>下单 {{ formatDateTime(row.ordered_at) }}</div>
                  <div v-if="row.closed_at">关闭 {{ formatDateTime(row.closed_at) }}</div>
                  <div v-if="row.cancelled_at">取消 {{ formatDateTime(row.cancelled_at) }}</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">暂无采购历史</div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>出库记录</span>
          <RouterLink
            class="ps-link"
            :to="{ name: 'inventory', query: { tab: 'movements', part_id: part.id } }"
          >
            查看全部流水（共 {{ issueTotal }} 条）
          </RouterLink>
        </div>
        <div class="ps-hint-box" style="margin-bottom: 10px">
          仅列出该物料的出库流水（含关联项目的领用出库）；冲销、移库与入库流水请前往库存流水查看。
        </div>
        <ErrorAlert :error="issueError" title="出库记录加载失败" />
        <div v-if="issueError" class="ps-actions" style="margin-top: 8px">
          <NButton size="small" @click="loadIssueHistory(issuePage)">重试</NButton>
        </div>
        <div v-if="issueMovements.length" class="ps-table-wrap" style="margin-top: 8px">
          <table class="ps-table">
            <thead>
              <tr>
                <th>时间</th>
                <th class="ps-num">出库数量</th>
                <th>批次 / 库位</th>
                <th>项目 / BOM</th>
                <th>原因</th>
                <th>操作者</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="movement in issueMovements" :key="movement.id">
                <td class="ps-nowrap">{{ formatDateTime(movement.occurred_at) }}</td>
                <td class="ps-num">
                  {{ formatQuantity(movement.delta_qty, movement.base_unit) }}
                  <div class="ps-muted">
                    {{ formatQuantity(movement.before_qty, movement.base_unit) }} →
                    {{ formatQuantity(movement.after_qty, movement.base_unit) }}
                  </div>
                </td>
                <td class="ps-wrap">
                  <div class="ps-mono">{{ movement.lot_code }}</div>
                  <div>
                    {{ movement.location_code }} {{ movement.location_name }}
                    <StatusTag
                      v-if="movement.location_availability === 'quarantine'"
                      kind="availability"
                      value="quarantine"
                    />
                  </div>
                </td>
                <td class="ps-wrap">
                  <template v-if="movement.project_id">
                    <RouterLink
                      class="ps-link ps-mono"
                      :to="{ name: 'project-detail', params: { id: movement.project_id } }"
                    >
                      {{ movement.project_code }}
                    </RouterLink>
                    <div class="ps-muted">{{ movement.project_name }}</div>
                    <RouterLink
                      v-if="movement.bom_id"
                      class="ps-link"
                      :to="{
                        name: 'bom-detail',
                        params: { id: movement.bom_id },
                        query: movement.bom_version_id
                          ? { version: movement.bom_version_id }
                          : {},
                      }"
                    >
                      {{ movement.bom_code }} {{ movement.bom_name }} /
                      {{ movement.bom_version }}
                    </RouterLink>
                  </template>
                  <span v-else class="ps-muted">未关联项目</span>
                </td>
                <td class="ps-wrap">{{ movement.reason || '—' }}</td>
                <td>{{ movement.actor_username ?? '系统' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">
          {{ issueLoading ? '加载中…' : issueError ? '加载失败' : '暂无出库记录' }}
        </div>
        <div v-if="issueTotal > issuePageSize" class="ps-pagination">
          <NPagination
            :page="issuePage"
            :page-size="issuePageSize"
            :item-count="issueTotal"
            @update:page="onIssuePage"
          />
        </div>
      </div>

      <AlternativePartsPanel :part-id="part.id" :can-edit="canEdit" />

      <div class="ps-card">
        <div class="ps-section-title">
          <span>外部数据来源</span>
          <span class="ps-muted">{{ part.external_sources.length }} 条人工确认记录</span>
        </div>
        <div v-if="part.external_sources.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>应用时间</th>
                <th>Provider / 外部 ID</th>
                <th>来源页面</th>
                <th>查询时间</th>
                <th>操作</th>
                <th>操作者</th>
                <th>应用字段</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="source in part.external_sources" :key="source.id">
                <td class="ps-nowrap">{{ formatDateTime(source.applied_at) }}</td>
                <td>
                  <div>{{ source.provider }}</div>
                  <div class="ps-muted ps-mono">{{ source.external_id }}</div>
                </td>
                <td class="ps-wrap">
                  <a
                    v-if="externalUrl(source.source_url)"
                    class="ps-link"
                    :href="externalUrl(source.source_url) ?? undefined"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {{ source.source_url }}
                  </a>
                  <span v-else class="ps-muted">—</span>
                </td>
                <td class="ps-nowrap">{{ formatDateTime(source.queried_at) }}</td>
                <td>{{ source.action === 'create' ? '建档' : '更新' }}</td>
                <td>{{ source.applied_by_username ?? '—' }}</td>
                <td class="ps-wrap">
                  <NTag
                    v-for="field in source.applied_fields"
                    :key="field"
                    size="small"
                    :bordered="false"
                    style="margin: 1px"
                  >
                    {{ field }}
                  </NTag>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">
          尚未应用外部供应商数据。外部信息必须经过人工逐字段确认后才会写入。
        </div>
      </div>

      <SupplierPartsPanel
        :part-id="part.id"
        :supplier-parts="part.supplier_parts"
        :can-edit="canEdit"
        @changed="load"
      />

      <AttachmentPanel
        :key="attachmentRefreshKey"
        :part-id="part.id"
        :can-edit="canEdit"
        :max-size="meta.uploadMaxSize"
        :allowed-extensions="meta.allowedExtensions"
      />
    </template>

    <NModal
      v-model:show="externalSearchOpen"
      preset="card"
      title="查询外部物料"
      :style="{ width: 'min(1080px, calc(100vw - 24px))' }"
    >
      <ExternalCandidateSearch
        action-label="用于对比"
        @select="onExternalCandidateSelected"
      />
    </NModal>

    <ExternalCompareModal
      v-if="part"
      v-model:show="compareOpen"
      :part="part"
      :candidate="externalCandidate"
      @applied="onExternalApplied"
      @links-updated="onLinksUpdated"
    />
  </div>
</template>
