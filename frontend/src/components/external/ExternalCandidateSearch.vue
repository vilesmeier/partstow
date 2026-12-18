<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { NAlert, NButton, NInput, NModal, NSelect, NSpin, NTag } from 'naive-ui'

import { externalApi } from '@/api/endpoints'
import type {
  ExternalCandidate,
  ExternalProviderInfo,
  ExternalSearchResponse,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { formatDateTime } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    actionLabel?: string
    allowManufacturer?: boolean
    disabled?: boolean
  }>(),
  { actionLabel: '使用此候选', allowManufacturer: true, disabled: false },
)

const emit = defineEmits<{
  (event: 'select', candidate: ExternalCandidate): void
}>()

const providers = ref<ExternalProviderInfo[]>([])
const providersLoading = ref(false)
const providersError = ref<unknown>(null)
const providerKey = ref<string | null>(null)

const queryMode = ref<'mpn' | 'sku' | 'keyword'>('mpn')
const queryText = ref('')
const manufacturer = ref('')
const page = ref(1)
const pageSize = 10

const searching = ref(false)
const searchError = ref<unknown>(null)
const result = ref<ExternalSearchResponse | null>(null)
const searched = ref(false)

const detail = ref<ExternalCandidate | null>(null)
const detailOpen = ref(false)
const detailLoading = ref(false)
const detailError = ref<unknown>(null)

const modeOptions = [
  { label: '按 MPN 查询', value: 'mpn' },
  { label: '按供应商 SKU 查询', value: 'sku' },
  { label: '按关键词查询', value: 'keyword' },
]

const providerOptions = computed(() =>
  providers.value.map((provider) => ({
    label: `${provider.name}${provider.available ? '' : provider.configured ? '（已禁用）' : '（未配置凭据）'}`,
    value: provider.key,
  })),
)

const selectedProvider = computed(
  () => providers.value.find((item) => item.key === providerKey.value) ?? null,
)

const canSearch = computed(() => {
  if (props.disabled) return false
  if (!queryText.value.trim()) return false
  return Boolean(selectedProvider.value?.available)
})

const pageCount = computed(() => {
  if (!result.value) return 1
  if (result.value.total !== null) {
    return Math.max(1, Math.ceil(result.value.total / result.value.page_size))
  }
  return result.value.items.length === result.value.page_size ? page.value + 1 : page.value
})

const hasNext = computed(() => {
  if (!result.value) return false
  if (result.value.total !== null) return page.value < pageCount.value
  return result.value.items.length === result.value.page_size
})

function safeUrl(value: string | null): string | null {
  if (!value) return null
  return /^https?:\/\//i.test(value) ? value : null
}

async function loadProviders(): Promise<void> {
  providersLoading.value = true
  providersError.value = null
  try {
    providers.value = await externalApi.providers()
    if (!providerKey.value) {
      const firstAvailable = providers.value.find((item) => item.available)
      providerKey.value = firstAvailable?.key ?? providers.value[0]?.key ?? null
    }
  } catch (err) {
    providersError.value = err
    providers.value = []
  } finally {
    providersLoading.value = false
  }
}

async function runSearch(nextPage = 1): Promise<void> {
  const provider = providerKey.value
  const text = queryText.value.trim()
  if (!provider || !text) return
  searching.value = true
  searchError.value = null
  detailError.value = null
  try {
    const params: Parameters<typeof externalApi.search>[0] = {
      provider,
      page: nextPage,
      page_size: pageSize,
    }
    if (queryMode.value === 'mpn') params.mpn = text
    else if (queryMode.value === 'sku') params.sku = text
    else params.keyword = text
    if (props.allowManufacturer && manufacturer.value.trim()) {
      params.manufacturer = manufacturer.value.trim()
    }
    const response = await externalApi.search(params)
    result.value = response
    page.value = nextPage
    searched.value = true
  } catch (err) {
    searchError.value = err
    result.value = null
    searched.value = true
  } finally {
    searching.value = false
  }
}

function resetSearch(): void {
  result.value = null
  searchError.value = null
  searched.value = false
  page.value = 1
}

function onModeChange(): void {
  resetSearch()
}

function submitSearch(): void {
  if (!canSearch.value) return
  void runSearch(1)
}

async function openDetail(candidate: ExternalCandidate): Promise<void> {
  detailOpen.value = true
  detailError.value = null
  detailLoading.value = true
  detail.value = candidate
  if (!candidate.snapshot_id) return
  try {
    const provider = candidate.provider
    detail.value = await externalApi.detail(provider, candidate.external_id)
  } catch (err) {
    detailError.value = err
  } finally {
    detailLoading.value = false
  }
}

function choose(candidate: ExternalCandidate): void {
  if (!candidate.snapshot_id) return
  detailOpen.value = false
  emit('select', candidate)
}

watch(
  () => props.disabled,
  (value) => {
    if (value) resetSearch()
  },
)

onMounted(() => {
  void loadProviders()
})
</script>

<template>
  <div class="ps-stack" style="gap: 12px">
    <ErrorAlert :error="providersError" title="外部 Provider 加载失败" />
    <div v-if="providersLoading" class="ps-muted">正在加载外部物料 Provider…</div>
    <NAlert
      v-else-if="!providers.length && !providersError"
      type="info"
      :bordered="false"
    >
      当前没有可用的外部物料 Provider。仍可手工创建和编辑物料；管理员可在“系统管理 → 外部 API”配置。
    </NAlert>
    <NAlert
      v-else-if="selectedProvider && !selectedProvider.available"
      type="warning"
      :bordered="false"
    >
      {{ selectedProvider.name }}
      {{ selectedProvider.configured ? '已被管理员禁用' : '尚未配置服务端凭据' }}，暂时无法查询候选。请继续手工录入，或联系管理员。
    </NAlert>

    <div class="ps-filters">
      <div class="ps-field">
        <span class="ps-field-label">Provider</span>
        <NSelect
          v-model:value="providerKey"
          :options="providerOptions"
          :disabled="providersLoading || !providers.length || disabled"
          placeholder="选择 Provider"
          @update:value="() => resetSearch()"
        />
      </div>
      <div class="ps-field">
        <span class="ps-field-label">查询方式</span>
        <NSelect
          v-model:value="queryMode"
          :options="modeOptions"
          :disabled="disabled"
          @update:value="onModeChange"
        />
      </div>
      <div class="ps-field">
        <span class="ps-field-label">{{ queryMode === 'keyword' ? '关键词' : queryMode === 'sku' ? '供应商 SKU' : 'MPN' }}</span>
        <NInput
          v-model:value="queryText"
          :disabled="disabled"
          :placeholder="queryMode === 'keyword' ? '例如 resistor 10k' : queryMode === 'sku' ? '例如 311-10.0KHRCT-ND' : '例如 RC0603FR-0710KL'"
          clearable
          @keyup.enter="submitSearch"
        />
      </div>
      <div v-if="allowManufacturer" class="ps-field">
        <span class="ps-field-label">制造商筛选（可选）</span>
        <NInput
          v-model:value="manufacturer"
          :disabled="disabled"
          placeholder="例如 Yageo"
          clearable
          @keyup.enter="submitSearch"
        />
      </div>
    </div>
    <div class="ps-actions">
      <NButton
        type="primary"
        :loading="searching"
        :disabled="!canSearch"
        @click="submitSearch"
      >
        查询候选物料
      </NButton>
      <span class="ps-muted">外部查询只读取候选信息，不会自动修改物料档案。</span>
    </div>

    <ErrorAlert :error="searchError" title="外部物料查询失败" />

    <div v-if="searching" class="ps-empty"><NSpin size="small" /> 正在查询外部物料…</div>
    <template v-else-if="result">
      <div class="ps-row" style="justify-content: space-between">
        <span class="ps-muted">
          共返回 {{ result.items.length }} 条候选<span v-if="result.total !== null">（总计 {{ result.total }} 条）</span>
          · 查询时间 {{ formatDateTime(result.queried_at) }}
          <NTag v-if="result.cached" size="small" :bordered="false">缓存</NTag>
        </span>
        <div class="ps-actions">
          <NButton size="small" :disabled="page <= 1" @click="runSearch(page - 1)">上一页</NButton>
          <span class="ps-muted">第 {{ page }} 页</span>
          <NButton size="small" :disabled="!hasNext" @click="runSearch(page + 1)">下一页</NButton>
        </div>
      </div>
      <div v-if="!result.items.length" class="ps-empty">没有找到匹配的候选物料，请调整查询条件。</div>
      <div v-else class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr>
              <th>MPN</th>
              <th>制造商</th>
              <th>名称</th>
              <th>封装</th>
              <th>供应商 SKU</th>
              <th>数据来源</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in result.items" :key="`${item.provider}-${item.external_id}`">
              <td class="ps-mono">{{ item.mpn ?? '—' }}</td>
              <td>{{ item.manufacturer ?? '—' }}</td>
              <td class="ps-wrap">{{ item.name ?? '—' }}</td>
              <td>{{ item.package ?? '—' }}</td>
              <td class="ps-mono">{{ item.supplier_sku ?? '—' }}</td>
              <td>{{ item.source ?? item.provider }}</td>
              <td>
                <div class="ps-actions">
                  <NButton size="small" @click="openDetail(item)">详情</NButton>
                  <NButton
                    size="small"
                    type="primary"
                    :disabled="!item.snapshot_id || disabled"
                    @click="choose(item)"
                  >
                    {{ actionLabel }}
                  </NButton>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <div v-else-if="searched && !searchError" class="ps-empty">没有查询结果。</div>

    <NModal
      v-model:show="detailOpen"
      preset="card"
      :title="detail ? `候选物料 · ${detail.mpn ?? detail.external_id}` : '候选物料'"
      :style="{ width: 'min(860px, calc(100vw - 24px))' }"
    >
      <div v-if="detail" class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="detailError" title="候选详情加载失败" />
        <div v-if="detailLoading" class="ps-muted">正在加载详情…</div>
        <dl class="ps-kv">
          <dt>Provider</dt>
          <dd>{{ detail.provider }} · {{ detail.source ?? '—' }}</dd>
          <dt>外部物料 ID</dt>
          <dd class="ps-mono">{{ detail.external_id }}</dd>
          <dt>MPN</dt>
          <dd class="ps-mono">{{ detail.mpn ?? '—' }}</dd>
          <dt>名称</dt>
          <dd class="ps-wrap">{{ detail.name ?? '—' }}</dd>
          <dt>制造商</dt>
          <dd>{{ detail.manufacturer ?? '—' }}</dd>
          <dt>描述</dt>
          <dd class="ps-wrap">{{ detail.description ?? '—' }}</dd>
          <dt>封装</dt>
          <dd>{{ detail.package ?? '—' }}</dd>
          <dt>分类候选</dt>
          <dd>{{ detail.category ?? '—' }}</dd>
          <dt>供应商 SKU</dt>
          <dd class="ps-mono">{{ detail.supplier_skus.length ? detail.supplier_skus.join('，') : '—' }}</dd>
          <dt>Datasheet</dt>
          <dd>
            <a
              v-if="safeUrl(detail.datasheet_url)"
              class="ps-link"
              :href="safeUrl(detail.datasheet_url) ?? undefined"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ detail.datasheet_url }}
            </a>
            <span v-else class="ps-muted">—</span>
          </dd>
          <dt>产品页面</dt>
          <dd>
            <a
              v-if="safeUrl(detail.product_url)"
              class="ps-link"
              :href="safeUrl(detail.product_url) ?? undefined"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ detail.product_url }}
            </a>
            <span v-else class="ps-muted">—</span>
          </dd>
          <dt>图片链接</dt>
          <dd>
            <a
              v-if="safeUrl(detail.image_url)"
              class="ps-link"
              :href="safeUrl(detail.image_url) ?? undefined"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ detail.image_url }}
            </a>
            <span v-else class="ps-muted">—</span>
          </dd>
          <dt>查询时间</dt>
          <dd>{{ formatDateTime(detail.queried_at) }}</dd>
        </dl>
        <NAlert v-if="detail.warnings.length" type="info" :bordered="false">
          数据提示：{{ detail.warnings.join('，') }}。缺失字段保持为空，不会生成虚假信息。
        </NAlert>
        <div class="ps-section-title">
          <span>技术参数（{{ detail.parameters.length }} 项）</span>
          <span class="ps-muted">单位未明确或无法解析时不会自动换算</span>
        </div>
        <div v-if="detail.parameters.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>参数</th>
                <th>原始值</th>
                <th>标准化键</th>
                <th>数值</th>
                <th>单位</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="param in detail.parameters" :key="`${param.key}-${param.raw_value}`">
                <td>{{ param.label }}</td>
                <td class="ps-wrap">{{ param.raw_value }}</td>
                <td class="ps-mono">{{ param.key }}</td>
                <td>{{ param.value ?? '—' }}</td>
                <td>{{ param.unit ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">Provider 未返回技术参数。</div>
        <div class="ps-actions">
          <NButton @click="detailOpen = false">关闭</NButton>
          <NButton
            type="primary"
            :disabled="!detail.snapshot_id || disabled"
            @click="choose(detail)"
          >
            {{ actionLabel }}
          </NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
