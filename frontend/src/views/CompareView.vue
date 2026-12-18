<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { NAlert, NButton, NInput, NTag, useMessage } from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { aiApi, comparisonApi, partsApi } from '@/api/endpoints'
import type {
  AiCompareSummaryResponse,
  AiPublicInfo,
  ComparisonCriterion,
  ComparisonResult,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import PartSelect from '@/components/PartSelect.vue'

const route = useRoute()
const router = useRouter()
const message = useMessage()

const selected = ref<{ id: string; label: string }[]>([])
const pickValue = ref<string | null>(null)
const criteria = ref<{ key: string; min: string; max: string; unit: string }[]>([])
const packageFilter = ref('')
const minAvailable = ref('')
const loading = ref(false)
const error = ref<unknown>(null)
const result = ref<ComparisonResult | null>(null)
const summary = ref<AiCompareSummaryResponse | null>(null)
const summaryError = ref<unknown>(null)
const summaryLoading = ref(false)
const summaryConfirm = ref(false)
const aiInfo = ref<AiPublicInfo | null>(null)

const canCompare = computed(() => selected.value.length >= 2 && selected.value.length <= 10)
const criteriaPayload = computed<ComparisonCriterion[]>(() =>
  criteria.value
    .filter((row) => row.key.trim() && (row.min.trim() || row.max.trim()))
    .map((row) => ({
      key: row.key.trim(),
      min: row.min.trim() || undefined,
      max: row.max.trim() || undefined,
      unit: row.unit.trim() || undefined,
    })),
)

function buildPayload() {
  return {
    part_ids: selected.value.map((item) => item.id),
    criteria: criteriaPayload.value.length ? criteriaPayload.value : undefined,
    package: packageFilter.value.trim() || undefined,
    min_available: minAvailable.value.trim() || undefined,
  }
}

function syncQuery(): void {
  void router.replace({
    name: 'compare',
    query: selected.value.length ? { parts: selected.value.map((item) => item.id).join(',') } : {},
  })
}

async function addSelected(): Promise<void> {
  if (!pickValue.value) return
  if (selected.value.some((item) => item.id === pickValue.value)) {
    message.warning('该物料已在比较列表中')
    return
  }
  if (selected.value.length >= 10) {
    message.warning('最多比较 10 个物料')
    return
  }
  try {
    const part = await partsApi.get(pickValue.value)
    selected.value = [
      ...selected.value,
      {
        id: part.id,
        label: `${part.internal_code} · ${part.name}${part.mpn ? ` (${part.mpn})` : ''}`,
      },
    ]
    pickValue.value = null
    syncQuery()
  } catch (err) {
    error.value = err
  }
}

function removeSelected(partId: string): void {
  selected.value = selected.value.filter((item) => item.id !== partId)
  result.value = null
  summary.value = null
  syncQuery()
}

function addCriterion(): void {
  criteria.value.push({ key: '', min: '', max: '', unit: '' })
}

function removeCriterion(index: number): void {
  criteria.value.splice(index, 1)
}

async function compare(): Promise<void> {
  if (!canCompare.value) {
    message.warning('请选择 2-10 个物料')
    return
  }
  loading.value = true
  error.value = null
  summary.value = null
  summaryError.value = null
  try {
    result.value = await comparisonApi.parts(buildPayload())
    summary.value = null
  } catch (err) {
    error.value = err
  } finally {
    loading.value = false
  }
}

async function generateSummary(): Promise<void> {
  if (!result.value) return
  if (!summaryConfirm.value) {
    message.warning('请先确认可以将比较数据发送到 AI Provider')
    return
  }
  summaryLoading.value = true
  summaryError.value = null
  try {
    summary.value = await aiApi.compareSummary({
      part_ids: selected.value.map((item) => item.id),
      criteria: criteriaPayload.value.length ? criteriaPayload.value : undefined,
      package: packageFilter.value.trim() || undefined,
      min_available: minAvailable.value.trim() || undefined,
      confirm_send: true,
    })
  } catch (err) {
    summaryError.value = err
  } finally {
    summaryLoading.value = false
  }
}

async function loadInitial(): Promise<void> {
  const raw = typeof route.query.parts === 'string' ? route.query.parts : ''
  const ids = raw
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
  if (!ids.length) return
  selected.value = ids.map((id) => ({ id, label: id }))
  const resolved = await Promise.all(
    ids.map(async (id) => {
      try {
        const part = await partsApi.get(id)
        return {
          id,
          label: `${part.internal_code} · ${part.name}${part.mpn ? ` (${part.mpn})` : ''}`,
        }
      } catch {
        return { id, label: id }
      }
    }),
  )
  selected.value = resolved
  if (ids.length >= 2) await compare()
}

function valueText(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  return String(value)
}

function reasonText(reason: string | null): string {
  return (
    {
      missing_definition: '部分物料缺少该参数定义',
      missing_value: '存在缺失值',
      definition_mismatch: '参数定义或单位族不一致',
      test_condition_mismatch: '测试条件不一致',
      no_values: '全部缺少值',
    }[reason ?? ''] ?? reason ?? ''
  )
}

onMounted(() => {
  void loadInitial()
  void (async () => {
    try {
      aiInfo.value = await aiApi.info()
    } catch {
      aiInfo.value = null
    }
  })()
})
</script>

<template>
  <div>
    <PageHeader
      title="器件比较"
      subtitle="基础比较不依赖 AI：对齐参数定义与单位，显示可用库存、测试条件和条件判定；AI 摘要仅为可选补充。"
    >
      <template #extra>
        <NButton @click="$router.push({ name: 'parts' })">返回物料列表</NButton>
      </template>
    </PageHeader>
    <div class="ps-card">
      <div class="ps-row" style="gap: 10px; align-items: end; flex-wrap: wrap">
        <div style="flex: 1; min-width: 240px">
          <label class="ps-field-label">添加物料（2-10 个）</label>
          <PartSelect v-model="pickValue" placeholder="搜索物料编号或名称" />
        </div>
        <NButton :disabled="!pickValue" @click="addSelected">添加</NButton>
        <NButton type="primary" :loading="loading" :disabled="!canCompare" @click="compare">开始比较</NButton>
      </div>
      <div v-if="selected.length" class="ps-row" style="gap: 6px; flex-wrap: wrap; margin-top: 10px">
        <NTag v-for="item in selected" :key="item.id" closable @close="removeSelected(item.id)">
          {{ item.label }}
        </NTag>
      </div>
      <div class="ps-form-grid" style="margin-top: 12px">
        <div class="ps-field">
          <label class="ps-field-label">封装（可选）</label>
          <NInput v-model:value="packageFilter" placeholder="例如 TO-247" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">最小可用库存（可选）</label>
          <NInput v-model:value="minAvailable" placeholder="例如 5" />
        </div>
      </div>
      <div style="margin-top: 10px">
        <div class="ps-row">
          <span class="ps-field-label">目标条件（参数数值范围，可选）</span>
          <NButton size="tiny" secondary @click="addCriterion">添加条件</NButton>
        </div>
        <div v-for="(row, index) in criteria" :key="index" class="ps-row" style="gap: 6px; margin-top: 6px">
          <NInput v-model:value="row.key" placeholder="参数 key，例如 vds" />
          <NInput v-model:value="row.min" placeholder="最小值" />
          <NInput v-model:value="row.max" placeholder="最大值" />
          <NInput v-model:value="row.unit" placeholder="单位，例如 V、mΩ" />
          <NButton size="tiny" @click="removeCriterion(index)">移除</NButton>
        </div>
        <div class="ps-muted">条件在服务端转换为本地基础单位后判定；无法可靠转换的条件不会被猜测。</div>
      </div>
    </div>

    <ErrorAlert :error="error" title="器件比较失败" />
    <template v-if="result">
      <div class="ps-card">
        <div class="ps-section-title">
          <span>比较概览</span>
          <span class="ps-muted">{{ result.parts.length }} 个物料</span>
        </div>
        <div class="ps-grid-cards">
          <div v-for="part in result.parts" :key="part.id" class="ps-stat">
            <div class="ps-stat-label">
              <RouterLink class="ps-link" :to="{ name: 'part-detail', params: { id: part.id } }">
                {{ part.internal_code }}
              </RouterLink>
              {{ part.name }}
            </div>
            <div class="ps-muted">
              {{ part.manufacturer_name ?? '无制造商' }} · {{ part.mpn ?? '无 MPN' }} · {{ part.package ?? '无封装' }}
            </div>
            <div style="margin-top: 6px">
              可用库存 <strong>{{ part.available_stock }} {{ part.base_unit }}</strong>
              · 在途 {{ part.in_transit }} · 库存状态 {{ part.stock_status }}
            </div>
            <div style="margin-top: 4px">
              <NTag size="small" :bordered="false" :type="part.meets_all_criteria ? 'success' : 'warning'">
                {{ part.meets_all_criteria ? '满足全部目标条件' : '未满足部分目标条件' }}
              </NTag>
            </div>
            <div v-for="criterion in part.criteria_results" :key="criterion.key" class="ps-muted">
              {{ criterion.label }}：{{ criterion.met ? '通过' : `未通过（${criterion.reason ?? '不满足'}）` }}
            </div>
            <div v-if="part.datasheet_links.length" class="ps-muted" style="margin-top: 4px">
              Datasheet：
              <template v-for="link in part.datasheet_links" :key="link.id">
                <a v-if="link.url" :href="link.url" class="ps-link" target="_blank" rel="noopener noreferrer">
                  {{ link.title }}
                </a>
                <span v-else>{{ link.title }}{{ link.filename ? `（${link.filename}）` : '' }}</span>
              </template>
            </div>
          </div>
        </div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">参数与库存对比</div>
        <div class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>参数</th>
                <th v-for="part in result.parts" :key="part.id">{{ part.internal_code }}</th>
                <th>可比性</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in result.parameters" :key="row.key">
                <td>
                  {{ row.label }}
                  <div class="ps-muted ps-mono">{{ row.key }}</div>
                  <div v-if="row.base_unit" class="ps-muted">{{ row.data_type }} / {{ row.base_unit }}</div>
                </td>
                <td v-for="part in result.parts" :key="part.id" class="ps-wrap">
                  <template v-if="row.values[part.id]">
                    {{ valueText(row.values[part.id].value) }} {{ row.values[part.id].unit ?? '' }}
                    <div v-if="row.values[part.id].conditions" class="ps-muted">
                      {{ row.values[part.id].conditions }}
                    </div>
                    <NTag
                      v-if="row.values[part.id].criteria_met !== null"
                      size="small"
                      :bordered="false"
                      :type="row.values[part.id].criteria_met ? 'success' : 'error'"
                    >
                      {{ row.values[part.id].criteria_met ? '满足条件' : '不满足条件' }}
                    </NTag>
                  </template>
                  <span v-else class="ps-muted">—</span>
                </td>
                <td>
                  <NTag size="small" :bordered="false" :type="row.comparable ? 'success' : 'warning'">
                    {{ row.comparable ? '可比较' : '不可比较' }}
                  </NTag>
                  <div v-if="row.reason" class="ps-muted">{{ reasonText(row.reason) }}</div>
                </td>
              </tr>
              <tr v-if="!result.parameters.length">
                <td :colspan="result.parts.length + 2" class="ps-muted">所选物料没有共同的参数定义。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>AI 比较摘要（可选）</span>
          <NTag size="small" :bordered="false">确定性比较不依赖 AI</NTag>
        </div>
        <div class="ps-muted" style="margin-bottom: 8px">
          AI 只读取上面已计算好的比较数据，用于总结差异、不可比较项和缺失信息；不会修改或替代数值结果。发送前请确认比较数据可传给管理员配置的 AI Provider。
        </div>
        <div v-if="aiInfo" class="ps-muted">数据处理策略：{{ aiInfo.data_policy }}<span v-if="!aiInfo.available">（当前 AI 服务未配置或未启用）</span></div>
        <label class="ps-scope-option" style="max-width: 100%">
          <input v-model="summaryConfirm" class="ps-checkbox" type="checkbox">
          <span>我同意将本次比较数据发送到外部 AI 服务生成摘要。</span>
        </label>
        <div class="ps-actions" style="margin-top: 8px">
          <NButton :loading="summaryLoading" :disabled="!summaryConfirm" @click="generateSummary">生成 AI 摘要</NButton>
        </div>
        <ErrorAlert :error="summaryError" title="AI 摘要失败" />
        <div v-if="summary" class="ps-stack" style="margin-top: 10px">
          <NAlert type="info" :bordered="false">{{ summary.summary }}</NAlert>
          <div v-if="summary.key_differences.length">
            <div class="ps-field-label">关键差异</div>
            <ul><li v-for="item in summary.key_differences" :key="item">{{ item }}</li></ul>
          </div>
          <div v-if="summary.caveats.length">
            <div class="ps-field-label">注意事项</div>
            <ul><li v-for="item in summary.caveats" :key="item">{{ item }}</li></ul>
          </div>
          <div v-if="summary.missing_information.length">
            <div class="ps-field-label">缺失信息</div>
            <ul><li v-for="item in summary.missing_information" :key="item">{{ item }}</li></ul>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
