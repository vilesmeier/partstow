<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NAlert, NButton, NInputNumber, NSelect, useDialog, useMessage } from 'naive-ui'
import { RouterLink } from 'vue-router'

import { isApiError } from '@/api/client'
import { bomsApi, purchaseRequestsApi, shortagePlansApi } from '@/api/endpoints'
import type {
  BomPlanAnalysisView,
  BomPlanConversionResult,
  BomPlanOverlapWarningView,
  BomPlanPartView,
  BomPlanRootInput,
  BomView,
  ShortageBasis,
} from '@/api/types'
import BomTreePanel from '@/components/project/BomTreePanel.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import { useAuthStore } from '@/stores/auth'
import {
  formatDateTime,
  formatQuantity,
  shortageBasisLabel,
  shortagePendingReasonLabel,
} from '@/utils/format'
import { isPositiveDecimal } from '@/utils/workflow'

const auth = useAuthStore()
const dialog = useDialog()
const message = useMessage()
const canPurchase = computed(() => auth.hasPermission('purchase.write'))

const boms = ref<BomView[]>([])
const loadingBoms = ref(false)
const bomsError = ref<unknown>(null)
const roots = ref<BomPlanRootInput[]>([])
const selectedVersionId = ref<string | null>(null)
const plannedQuantity = ref<number | null>(1)
const basis = ref<ShortageBasis>('realtime')
const notes = ref('')
const analysis = ref<BomPlanAnalysisView | null>(null)
const analysisError = ref<unknown>(null)
const overlapWarnings = ref<BomPlanOverlapWarningView[]>([])
const analyzing = ref(false)
const confirmOverlap = ref(false)
const viewMode = ref<'aggregate' | 'tree'>('aggregate')
const treeRootId = ref<string | null>(null)
const planFilter = ref<'all' | 'shortage' | 'pending' | 'in_transit'>('all')
const planFilterOptions = [
  { label: '全部结果', value: 'all' },
  { label: '仅缺料物料', value: 'shortage' },
  { label: '仅有在途物料', value: 'in_transit' },
  { label: '仅待处理行', value: 'pending' },
]

const converting = ref(false)
const conversionError = ref<unknown>(null)
const conversionResult = ref<BomPlanConversionResult | null>(null)
const duplicateRequestIds = ref<string[]>([])

const versionOptions = computed(() => {
  const options: {
    label: string
    value: string
    description: string
  }[] = []
  for (const bom of boms.value) {
    for (const version of bom.versions) {
      options.push({
        label: `${bom.project_code}/${bom.code}@${version.version}（${version.state} · ${version.item_count} 项）`,
        value: version.id,
        description: `${bom.project_name} · ${bom.name}`,
      })
    }
  }
  return options
})

const versionIndex = computed(() => {
  const map = new Map<string, BomView>()
  for (const bom of boms.value) {
    for (const version of bom.versions) map.set(version.id, bom)
  }
  return map
})

const treeRootOptions = computed(() =>
  roots.value.map((root) => ({
    label: `${rootLabel(root.bom_version_id)} · 计划 ${root.planned_quantity}`,
    value: root.bom_version_id,
  })),
)

const canAnalyze = computed(() => roots.value.length > 0)

function rootLabel(versionId: string): string {
  if (!versionId) return '—'
  if (analysis.value) {
    const root = analysis.value.roots.find((item) => item.bom_version_id === versionId)
    if (root) return `${root.project_code}/${root.bom_code}@${root.version}`
  }
  const bom = versionIndex.value.get(versionId)
  const version = bom?.versions.find((item) => item.id === versionId)
  return bom && version ? `${bom.project_code}/${bom.code}@${version.version}` : versionId
}

async function loadBoms(): Promise<void> {
  loadingBoms.value = true
  bomsError.value = null
  try {
    const result = await bomsApi.list({ page: 1, page_size: 100, sort: 'code' })
    boms.value = result.items
  } catch (err) {
    boms.value = []
    bomsError.value = err
  } finally {
    loadingBoms.value = false
  }
}

function addRoot(): void {
  const versionId = selectedVersionId.value
  if (!versionId) {
    message.warning('请选择 BOM 版本')
    return
  }
  const quantity = plannedQuantity.value
  if (quantity === null || !Number.isInteger(quantity) || quantity < 1) {
    message.warning('计划数量须为大于 0 的整数')
    return
  }
  roots.value = [...roots.value, { bom_version_id: versionId, planned_quantity: quantity }]
  selectedVersionId.value = null
  plannedQuantity.value = 1
  clearAnalysis()
}

function removeRoot(index: number): void {
  roots.value = roots.value.filter((_, row) => row !== index)
  clearAnalysis()
}

function clearAnalysis(): void {
  planFilter.value = 'all'
  analysis.value = null
  analysisError.value = null
  overlapWarnings.value = []
  confirmOverlap.value = false
  conversionResult.value = null
  conversionError.value = null
  duplicateRequestIds.value = []
  treeRootId.value = null
}

function updateRootQuantity(index: number, value: number | null): void {
  const current = roots.value[index]
  if (!current) return
  if (value === null || !Number.isInteger(value) || value < 1) return
  current.planned_quantity = value
  if (analysis.value) clearAnalysis()
}

async function analyze(confirmed = confirmOverlap.value): Promise<void> {
  if (!roots.value.length) return
  analyzing.value = true
  analysisError.value = null
  analysis.value = null
  overlapWarnings.value = []
  conversionResult.value = null
  conversionError.value = null
  duplicateRequestIds.value = []
  try {
    const result = await shortagePlansApi.analyze({
      roots: roots.value.map((root) => ({ ...root })),
      confirm_overlap: confirmed,
    })
    analysis.value = result
    overlapWarnings.value = result.overlap_warnings
    confirmOverlap.value = confirmed
    treeRootId.value = result.roots[0]?.bom_version_id ?? null
  } catch (err) {
    if (isApiError(err) && err.code === 'bom_plan_overlap') {
      const details = err.details as { overlap_warnings?: BomPlanOverlapWarningView[] } | null
      overlapWarnings.value = details?.overlap_warnings ?? []
      analysisError.value = err
    } else {
      analysisError.value = err
    }
  } finally {
    analyzing.value = false
  }
}

function confirmAndAnalyze(): void {
  confirmOverlap.value = true
  void analyze(true)
}

const parts = computed<BomPlanPartView[]>(() => {
  const rows = analysis.value?.parts ?? []
  if (planFilter.value === 'pending') return []
  if (planFilter.value === 'shortage') {
    return rows.filter(
      (part) =>
        isPositiveDecimal(part.realtime_shortage) || isPositiveDecimal(part.projected_shortage),
    )
  }
  if (planFilter.value === 'in_transit') {
    return rows.filter((part) => isPositiveDecimal(part.in_transit))
  }
  return rows
})

const partRootLabels = computed(() => {
  const map = new Map<string, string>()
  for (const root of analysis.value?.roots ?? []) {
    map.set(root.bom_version_id, `${root.project_code}/${root.bom_code}@${root.version}`)
  }
  return map
})

function convert(): void {
  if (!analysis.value || !canPurchase.value) return
  dialog.warning({
    title: '将备料计划缺料转为采购申请',
    content: `计划根数 ${roots.value.length}，计算基准 ${shortageBasisLabel(basis.value)}。将为当前仍有缺口的物料各创建一条采购申请；相同计划重复提交会被服务端拒绝。确认继续？`,
    positiveText: '确认生成',
    negativeText: '取消',
    onPositiveClick: async () => {
      converting.value = true
      conversionError.value = null
      conversionResult.value = null
      duplicateRequestIds.value = []
      try {
        conversionResult.value = await purchaseRequestsApi.fromShortagePlan({
          roots: roots.value.map((root) => ({ ...root })),
          confirm_overlap: confirmOverlap.value,
          basis: basis.value,
          notes: notes.value.trim() || null,
        })
        message.success('备料计划采购申请已生成')
      } catch (err) {
        conversionError.value = err
        if (isApiError(err) && err.code === 'purchase_request_exists') {
          const details = err.details as { request_ids?: unknown } | null
          if (details && Array.isArray(details.request_ids)) {
            duplicateRequestIds.value = details.request_ids.filter(
              (id): id is string => typeof id === 'string',
            )
          }
        }
      } finally {
        converting.value = false
      }
    },
  })
}

function requestLink(requestId: string) {
  return { name: 'purchase', query: { tab: 'requests', request_id: requestId } }
}

onMounted(() => {
  void loadBoms()
})
</script>

<template>
  <div>
    <PageHeader
      title="备料分析"
      subtitle="选择一个或多个 BOM 版本作为生产计划，合并多级需求；可选独立项目或确认重叠的根计划"
    />

    <div class="ps-card">
      <div class="ps-section-title">
        <span>生产计划根 BOM</span>
        <span class="ps-muted">一个根 = 一个 BOM 版本 + 计划制作数量</span>
      </div>
      <ErrorAlert :error="bomsError" title="BOM 选项加载失败" />
      <div class="ps-toolbar">
        <div class="ps-field" style="min-width: 320px; max-width: 520px">
          <label class="ps-field-label">添加 BOM 版本</label>
          <NSelect
            v-model:value="selectedVersionId"
            :options="versionOptions"
            :loading="loadingBoms"
            filterable
            placeholder="搜索项目 / BOM / 版本"
          />
        </div>
        <div class="ps-field" style="max-width: 180px">
          <label class="ps-field-label">计划数量（整机 / 套）</label>
          <NInputNumber
            v-model:value="plannedQuantity"
            :min="1"
            :precision="0"
            :show-button="false"
            style="width: 100%"
          />
        </div>
        <div class="ps-field" style="align-self: flex-end">
          <NButton type="primary" :loading="loadingBoms" @click="addRoot">添加根计划</NButton>
        </div>
      </div>
      <div v-if="roots.length" class="ps-table-wrap" style="margin-top: 10px">
        <table class="ps-table">
          <thead>
            <tr>
              <th>根 BOM 版本</th>
              <th>计划数量</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(root, index) in roots" :key="`${root.bom_version_id}-${index}`">
              <td>{{ rootLabel(root.bom_version_id) }}</td>
              <td>
                <NInputNumber
                  :value="root.planned_quantity"
                  :min="1"
                  :precision="0"
                  :show-button="false"
                  style="width: 130px"
                  @update:value="(value: number | null) => updateRootQuantity(index, value)"
                />
              </td>
              <td>
                <button type="button" class="ps-link" @click="removeRoot(index)">移除</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="ps-empty">尚未添加根计划。请选择 BOM 版本与计划数量后点击“添加根计划”。</div>
      <div class="ps-actions" style="margin-top: 10px">
        <NButton type="primary" :disabled="!canAnalyze" :loading="analyzing" @click="analyze()">
          分析备料需求
        </NButton>
        <span class="ps-muted">不自动占用、预留或扣减库存；库存与在途只作为计算输入。</span>
      </div>
      <ErrorAlert :error="analysisError" title="备料分析失败" style="margin-top: 10px" />
      <NAlert
        v-if="overlapWarnings.length && !analysis"
        type="warning"
        :bordered="false"
        title="检测到根计划重叠"
        style="margin-top: 10px"
      >
        <div v-for="warning in overlapWarnings" :key="`${warning.root_bom_version_id}-${warning.other_root_bom_version_id}`">
          {{ warning.message }}
        </div>
        <div style="margin-top: 8px">
          <NButton type="warning" :loading="analyzing" @click="confirmAndAnalyze">
            我已确认这是额外独立制作，继续合并分析
          </NButton>
        </div>
      </NAlert>
    </div>

    <template v-if="analysis">
      <div class="ps-card">
        <div class="ps-section-title">
          <span>分析结果</span>
          <div class="ps-row">
            <NButton
              size="small"
              :type="viewMode === 'aggregate' ? 'primary' : 'default'"
              @click="viewMode = 'aggregate'"
            >
              聚合需求
            </NButton>
            <NButton
              size="small"
              :type="viewMode === 'tree' ? 'primary' : 'default'"
              @click="viewMode = 'tree'"
            >
              树形视图
            </NButton>
          </div>
        </div>
        <dl class="ps-kv">
          <dt>根计划</dt>
          <dd>
            <div v-for="root in analysis.roots" :key="`${root.bom_version_id}-${root.planned_quantity}`">
              {{ root.project_code }}/{{ root.bom_code }}@{{ root.version }} · 计划 {{ root.planned_quantity }}
            </div>
          </dd>
          <dt>计算时间</dt>
          <dd>{{ formatDateTime(analysis.calculated_at) }}</dd>
          <dt>齐套情况</dt>
          <dd>
            实时：{{ analysis.ready_now ? '已齐套' : '未齐套' }} · 预计：{{ analysis.ready_projected ? '可齐套' : '未齐套' }}
            <span v-if="analysis.pending.length" class="ps-muted">
              （{{ analysis.pending.length }} 条待处理行，结果不完整）
            </span>
          </dd>
        </dl>
        <div v-if="overlapWarnings.length" class="ps-hint-box" style="margin-top: 8px">
          <div v-for="warning in overlapWarnings" :key="`${warning.root_bom_version_id}-${warning.other_root_bom_version_id}`">
            {{ warning.message }}
          </div>
        </div>
      </div>

      <template v-if="viewMode === 'tree'">
        <div class="ps-card">
          <div class="ps-section-title">
            <span>根计划树形视图</span>
            <NSelect
              v-model:value="treeRootId"
              :options="treeRootOptions"
              style="max-width: 420px"
              placeholder="选择根计划"
            />
          </div>
          <BomTreePanel :version-id="treeRootId ?? ''" />
        </div>
      </template>

      <template v-else>
        <div class="ps-card">
          <div class="ps-section-title">
            <span>聚合物料需求（{{ parts.length }} / {{ analysis.parts.length }}）</span>
            <div class="ps-row">
              <NSelect
                v-model:value="planFilter"
                :options="planFilterOptions"
                style="width: 180px"
              />
              <span class="ps-muted">可用库存与在途按物料全局只统计一次</span>
            </div>
          </div>
          <div v-if="parts.length" class="ps-table-wrap">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>物料</th>
                  <th class="ps-num">总需求</th>
                  <th v-for="root in analysis.roots" :key="root.bom_version_id" class="ps-num">
                    {{ partRootLabels.get(root.bom_version_id) }}
                  </th>
                  <th class="ps-num">可用</th>
                  <th class="ps-num">在途</th>
                  <th class="ps-num">实时缺口</th>
                  <th class="ps-num">预计缺口</th>
                  <th>来源 / 位号</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="part in parts" :key="part.part_id">
                  <td class="ps-wrap">
                    <RouterLink class="ps-link ps-mono" :to="{ name: 'part-detail', params: { id: part.part_id } }">
                      {{ part.internal_code }}
                    </RouterLink>
                    <div>{{ part.name }}</div>
                    <div class="ps-muted">{{ part.manufacturer_name ?? '—' }} / {{ part.mpn ?? '—' }}</div>
                  </td>
                  <td class="ps-num">{{ formatQuantity(part.requirement, part.base_unit) }}</td>
                  <td v-for="(rootReq, index) in part.root_requirements" :key="index" class="ps-num">
                    {{ formatQuantity(rootReq.requirement, part.base_unit) }}
                  </td>
                  <td class="ps-num">{{ formatQuantity(part.available_stock, part.base_unit) }}</td>
                  <td class="ps-num">{{ formatQuantity(part.in_transit, part.base_unit) }}</td>
                  <td class="ps-num" :style="isPositiveDecimal(part.realtime_shortage) ? 'color: var(--ps-danger)' : ''">
                    {{ formatQuantity(part.realtime_shortage, part.base_unit) }}
                  </td>
                  <td class="ps-num" :style="isPositiveDecimal(part.projected_shortage) ? 'color: var(--ps-warning)' : ''">
                    {{ formatQuantity(part.projected_shortage, part.base_unit) }}
                  </td>
                  <td class="ps-wrap">
                    <div>{{ part.designators.join(', ') || '—' }}</div>
                    <div v-for="(source, index) in part.sources" :key="index" class="ps-muted">
                      {{ source.level }} 级：{{ source.path.map((step) => `${step.bom_code}@${step.version}`).join(' → ') }}
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ps-empty">没有已匹配物料需求</div>
        </div>
      </template>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>待处理 / 排除行</span>
          <span class="ps-muted">待处理行不会被当作零需求</span>
        </div>
        <div class="ps-row">
          <span class="ps-hint-box">待处理 {{ analysis.pending.length }} 行</span>
          <span class="ps-hint-box">排除（DNP / 停用）{{ analysis.excluded.length }} 行</span>
        </div>
        <div v-if="analysis.pending.length" class="ps-table-wrap" style="margin-top: 8px">
          <table class="ps-table">
            <thead>
              <tr>
                <th>位号</th>
                <th class="ps-num">数量</th>
                <th>原因</th>
                <th>路径</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(item, index) in analysis.pending" :key="`pending-${index}-${item.bom_item_id}`">
                <td>{{ item.designators || '—' }}</td>
                <td class="ps-num">{{ formatQuantity(item.quantity, item.unit) }}</td>
                <td>{{ shortagePendingReasonLabel(item.reason) }}</td>
                <td class="ps-wrap ps-muted">
                  {{ item.path.map((step) => `${step.bom_code}@${step.version}[${step.designators || '—'}]`).join(' → ') }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="analysis.excluded.length" class="ps-table-wrap" style="margin-top: 8px">
          <table class="ps-table">
            <thead>
              <tr>
                <th>排除行位号</th>
                <th>原因</th>
                <th>路径</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(item, index) in analysis.excluded" :key="`excluded-${index}-${item.bom_item_id}`">
                <td>{{ item.designators || '—' }}</td>
                <td>{{ shortagePendingReasonLabel(item.reason) }}</td>
                <td class="ps-wrap ps-muted">
                  {{ item.path.map((step) => `${step.bom_code}@${step.version}`).join(' → ') }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>采购转化</span>
          <span class="ps-muted">生成前会确认影响范围；相同计划重复提交会被拒绝</span>
        </div>
        <div class="ps-form-grid">
          <div class="ps-field">
            <label class="ps-field-label">计算基准</label>
            <NSelect
              v-model:value="basis"
              :options="[
                { label: '实时缺口（仅扣可用库存）', value: 'realtime' },
                { label: '预计缺口（再扣在途）', value: 'projected' },
              ]"
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">备注（写入采购申请）</label>
            <NInput v-model:value="notes" />
          </div>
        </div>
        <div v-if="conversionResult" class="ps-hint-box" style="margin-top: 8px">
          已创建 {{ conversionResult.created.length }} 条采购申请（{{ shortageBasisLabel(conversionResult.basis) }}）：
          <div v-for="item in conversionResult.created" :key="item.purchase_request_id">
            <RouterLink class="ps-link" :to="requestLink(item.purchase_request_id)">
              {{ item.part_id }} · {{ item.requested_qty }}
            </RouterLink>
          </div>
        </div>
        <ErrorAlert :error="conversionError" title="采购转化失败" style="margin-top: 8px" />
        <NAlert
          v-if="duplicateRequestIds.length"
          type="warning"
          :bordered="false"
          title="已存在相同计划的采购申请"
          style="margin-top: 8px"
        >
          <RouterLink
            v-for="requestId in duplicateRequestIds"
            :key="requestId"
            class="ps-link"
            :to="requestLink(requestId)"
          >
            采购申请 {{ requestId }}
          </RouterLink>
        </NAlert>
        <div class="ps-actions" style="margin-top: 8px">
          <NButton
            v-if="canPurchase"
            type="primary"
            :loading="converting"
            :disabled="!analysis.parts.length"
            @click="convert"
          >
            生成采购申请
          </NButton>
          <span v-else class="ps-muted">当前账号没有 purchase.write 权限，仅可查看备料分析。</span>
        </div>
      </div>
    </template>
  </div>
</template>
