<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NAlert, NButton, NInput, NTag, useMessage } from 'naive-ui'
import { RouterLink } from 'vue-router'

import { aiApi } from '@/api/endpoints'
import type { AiPublicInfo, AiSearchResponse } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'

const message = useMessage()
const query = ref('')
const confirmSend = ref(false)
const loading = ref(false)
const error = ref<unknown>(null)
const result = ref<AiSearchResponse | null>(null)
const aiInfo = ref<AiPublicInfo | null>(null)

const targetLabels: Record<string, string> = {
  parts: '物料',
  projects: '项目',
  shortage: 'BOM 缺料',
  purchase_orders: '采购订单',
  part_usage: '物料使用位置',
  bom_diff: 'BOM 版本差异',
}

const targetLabel = computed(() =>
  result.value ? targetLabels[result.value.target] ?? result.value.target : '',
)

const pendingItems = computed(() => {
  const pending = result.value?.results.resolved?.['pending']
  return Array.isArray(pending) ? (pending as Record<string, unknown>[]) : []
})

function text(item: Record<string, unknown>, key: string): string {
  const value = item[key]
  if (value === null || value === undefined) return '—'
  if (Array.isArray(value)) return value.map(String).join(', ')
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function linkFor(item: Record<string, unknown>): { name: string; id: string } | null {
  if (!result.value) return null
  if (result.value.target === 'parts') return { name: 'part-detail', id: String(item.id) }
  if (result.value.target === 'projects') return { name: 'project-detail', id: String(item.id) }
  if (result.value.target === 'purchase_orders') return { name: 'purchase-order-detail', id: String(item.id) }
  return null
}

function sideRecord(item: Record<string, unknown>, key: string): Record<string, unknown> {
  const value = item[key]
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {}
}

function diffDesignators(item: Record<string, unknown>): string {
  return `${text(sideRecord(item, 'base'), 'designators')} → ${text(sideRecord(item, 'other'), 'designators')}`
}

function diffFields(item: Record<string, unknown>): string {
  const fields = item.changed_fields
  return Array.isArray(fields) && fields.length ? fields.map(String).join(', ') : '—'
}

onMounted(async () => {
  try {
    aiInfo.value = await aiApi.info()
  } catch {
    aiInfo.value = null
  }
})

async function search(): Promise<void> {
  if (!query.value.trim()) {
    message.warning('请输入自然语言查询')
    return
  }
  if (!confirmSend.value) {
    message.warning('请确认查询文本会发送到 AI Provider')
    return
  }
  loading.value = true
  error.value = null
  result.value = null
  try {
    result.value = await aiApi.search({
      query: query.value.trim(),
      confirm_send: true,
      limit: 20,
    })
  } catch (err) {
    error.value = err
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div>
    <PageHeader
      title="AI 自然语言搜索"
      subtitle="把自然语言解析为受控的结构化查询条件，再由现有物料/项目/BOM/采购服务执行真实查询；不会执行 AI 生成的 SQL。"
    >
      <template #extra>
        <NButton @click="$router.push({ name: 'parts' })">传统高级搜索</NButton>
      </template>
    </PageHeader>
    <div class="ps-card">
      <ErrorAlert :error="error" title="AI 搜索失败" />
      <div v-if="aiInfo" class="ps-muted" style="margin-bottom: 8px">数据处理策略：{{ aiInfo.data_policy }}<span v-if="!aiInfo.available">（当前 AI 服务未配置或未启用，提交会失败；传统搜索仍可用）</span></div>
      <div class="ps-field">
        <label class="ps-field-label">查询</label>
        <NInput
          v-model:value="query"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 5 }"
          placeholder="例如：找 1200V 且导通电阻不超过 50mΩ、有库存的 MOSFET"
          @keyup.ctrl.enter="search"
        />
      </div>
      <label class="ps-scope-option" style="max-width: 100%; margin-top: 8px">
        <input v-model="confirmSend" class="ps-checkbox" type="checkbox">
        <span>我已知晓查询文本会发送到管理员配置的外部 AI 服务，结果来源于 PartStow 真实业务数据。</span>
      </label>
      <div class="ps-actions" style="margin-top: 10px">
        <NButton type="primary" :loading="loading" :disabled="!confirmSend" @click="search">解析并查询</NButton>
        <span class="ps-muted">AI Provider 不可用时，现有高级搜索仍可正常使用。</span>
      </div>
    </div>

    <template v-if="result">
      <div class="ps-card">
        <div class="ps-section-title">
          <span>解析结果</span>
          <NTag :bordered="false">{{ targetLabel }}</NTag>
        </div>
        <div v-if="result.explanation" class="ps-muted">{{ result.explanation }}</div>
        <div class="ps-hint-box" style="margin-top: 8px">
          <div class="ps-field-label">结构化条件</div>
          <pre style="white-space: pre-wrap; word-break: break-word; margin: 0">{{ JSON.stringify(result.conditions, null, 2) }}</pre>
        </div>
        <NAlert v-if="result.results.assumptions.length" type="info" :bordered="false" style="margin-top: 8px">
          {{ result.results.assumptions.join('；') }}
        </NAlert>
        <div class="ps-muted" style="margin-top: 8px">
          共 {{ result.results.total }} 条结果，最多显示 {{ result.results.page_size }} 条。任务 ID
          <span class="ps-mono">{{ result.job_id }}</span>
        </div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">查询结果</div>
        <div v-if="result.results.items.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead v-if="result.target === 'parts'">
              <tr><th>物料</th><th>MPN</th><th>制造商</th><th>库存</th><th>状态</th></tr>
            </thead>
            <thead v-else-if="result.target === 'projects'">
              <tr><th>项目</th><th>名称</th><th>状态</th><th>负责人</th></tr>
            </thead>
            <thead v-else-if="result.target === 'shortage'">
              <tr><th>物料</th><th>需求</th><th>可用库存</th><th>在途</th><th>实时缺料</th><th>预计缺料</th></tr>
            </thead>
            <thead v-else-if="result.target === 'purchase_orders'">
              <tr><th>订单</th><th>供应商</th><th>状态</th><th>下单时间</th></tr>
            </thead>
            <thead v-else-if="result.target === 'bom_diff'">
              <tr><th>变化</th><th>位号（基准 → 目标）</th><th>物料</th><th>变更字段</th></tr>
            </thead>
            <thead v-else>
              <tr><th>项目</th><th>BOM</th><th>版本</th><th>位号</th><th>数量</th></tr>
            </thead>
            <tbody>
              <template v-for="item in result.results.items" :key="String(item.id ?? JSON.stringify(item))">
                <tr v-if="result.target === 'parts'">
                  <td>
                    <RouterLink v-if="linkFor(item)" class="ps-link" :to="{ name: linkFor(item)!.name, params: { id: linkFor(item)!.id } }">
                      {{ text(item, 'internal_code') }}
                    </RouterLink>
                    <div class="ps-muted">{{ text(item, 'name') }}</div>
                  </td>
                  <td class="ps-mono">{{ text(item, 'mpn') }}</td>
                  <td>{{ text(item, 'manufacturer_name') }}</td>
                  <td>{{ text(item, 'available_stock') }} {{ text(item, 'base_unit') }}</td>
                  <td>{{ text(item, 'stock_status') }}</td>
                </tr>
                <tr v-else-if="result.target === 'projects'">
                  <td>
                    <RouterLink v-if="linkFor(item)" class="ps-link" :to="{ name: linkFor(item)!.name, params: { id: linkFor(item)!.id } }">
                      {{ text(item, 'code') }}
                    </RouterLink>
                  </td>
                  <td>{{ text(item, 'name') }}</td>
                  <td>{{ text(item, 'status') }}</td>
                  <td>{{ text(item, 'owner_username') }}</td>
                </tr>
                <tr v-else-if="result.target === 'shortage'">
                  <td>
                    <RouterLink
                      v-if="item.part_id"
                      class="ps-link"
                      :to="{ name: 'part-detail', params: { id: String(item.part_id) } }"
                    >
                      {{ text(item, 'internal_code') }}
                    </RouterLink>
                    <div class="ps-muted">{{ text(item, 'name') }}</div>
                  </td>
                  <td>{{ text(item, 'requirement') }} {{ text(item, 'base_unit') }}</td>
                  <td>{{ text(item, 'available_stock') }}</td>
                  <td>{{ text(item, 'in_transit') }}</td>
                  <td>{{ text(item, 'realtime_shortage') }}</td>
                  <td>{{ text(item, 'projected_shortage') }}</td>
                </tr>
                <tr v-else-if="result.target === 'purchase_orders'">
                  <td>
                    <RouterLink v-if="linkFor(item)" class="ps-link" :to="{ name: linkFor(item)!.name, params: { id: linkFor(item)!.id } }">
                      {{ text(item, 'order_no') }}
                    </RouterLink>
                  </td>
                  <td>{{ text(item, 'supplier_name') }}</td>
                  <td>{{ text(item, 'state') }}</td>
                  <td>{{ text(item, 'ordered_at') }}</td>
                </tr>
                <tr v-else-if="result.target === 'bom_diff'">
                  <td>{{ text(item, 'change_type') }}</td>
                  <td class="ps-mono">{{ diffDesignators(item) }}</td>
                  <td>
                    {{ text(sideRecord(item, 'other'), 'part_id') !== '—'
                      ? text(sideRecord(item, 'other'), 'part_id')
                      : text(sideRecord(item, 'base'), 'part_id') }}
                  </td>
                  <td>{{ diffFields(item) }}</td>
                </tr>
                <tr v-else>
                  <td>
                    <RouterLink
                      v-if="item.project_id"
                      class="ps-link"
                      :to="{ name: 'project-detail', params: { id: String(item.project_id) } }"
                    >
                      {{ text(item, 'project_code') }}
                    </RouterLink>
                  </td>
                  <td>{{ text(item, 'bom_code') }} / {{ text(item, 'bom_name') }}</td>
                  <td>{{ text(item, 'version') }}</td>
                  <td>{{ text(item, 'designators') }}</td>
                  <td>{{ text(item, 'quantity') }} {{ text(item, 'unit') }}</td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">没有匹配的业务数据。</div>
        <div v-if="pendingItems.length" style="margin-top: 10px">
          <div class="ps-field-label">BOM 未匹配/待处理行（{{ pendingItems.length }}）</div>
          <div v-for="item in pendingItems" :key="String(item.bom_item_id)" class="ps-muted">
            {{ text(item, 'raw_mpn') ?? text(item, 'raw_name') }}：{{ text(item, 'message') }}
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
