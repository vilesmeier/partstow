<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { NAlert, NButton, NCheckbox, NInput, NSpin, NTag, useMessage } from 'naive-ui'

import { externalApi } from '@/api/endpoints'
import type { ExternalProviderInfo, ProviderTestResult } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { formatDateTime } from '@/utils/format'

interface ProviderDraft {
  enabled: boolean
  timeoutSeconds: string
  rateLimit: string
  cacheTtl: string
}

const message = useMessage()
const providers = ref<ExternalProviderInfo[]>([])
const drafts = reactive<Record<string, ProviderDraft>>({})
const loading = ref(false)
const error = ref<unknown>(null)
const actionError = ref<unknown>(null)
const savingKey = ref<string | null>(null)
const testingKey = ref<string | null>(null)
const testResults = reactive<Record<string, ProviderTestResult>>({})

function resetDrafts(items: ExternalProviderInfo[]): void {
  for (const key of Object.keys(drafts)) delete drafts[key]
  for (const provider of items) {
    drafts[provider.key] = {
      enabled: provider.enabled,
      timeoutSeconds: String(provider.timeout_seconds),
      rateLimit: String(provider.rate_limit_per_minute),
      cacheTtl: String(provider.cache_ttl_seconds),
    }
  }
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    providers.value = await externalApi.providers()
    resetDrafts(providers.value)
  } catch (err) {
    error.value = err
    providers.value = []
  } finally {
    loading.value = false
  }
}

function parseNumber(value: string): number | null {
  if (!value.trim()) return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

async function save(provider: ExternalProviderInfo): Promise<void> {
  actionError.value = null
  const draft = drafts[provider.key]
  if (!draft) return
  const timeout = parseNumber(draft.timeoutSeconds)
  const rateLimit = parseNumber(draft.rateLimit)
  const cacheTtl = parseNumber(draft.cacheTtl)
  if (timeout === null || timeout < 1 || timeout > 60) {
    message.warning('请求超时需为 1–60 秒')
    return
  }
  if (rateLimit === null || !Number.isInteger(rateLimit) || rateLimit < 1 || rateLimit > 600) {
    message.warning('每分钟限流需为 1–600 的整数')
    return
  }
  if (cacheTtl === null || !Number.isInteger(cacheTtl) || cacheTtl < 0 || cacheTtl > 86400) {
    message.warning('缓存 TTL 需为 0–86400 的整数秒')
    return
  }
  savingKey.value = provider.key
  try {
    const updated = await externalApi.updateProvider(provider.key, {
      enabled: draft.enabled,
      timeout_seconds: timeout,
      rate_limit_per_minute: rateLimit,
      cache_ttl_seconds: cacheTtl,
    })
    providers.value = providers.value.map((item) =>
      item.key === updated.key ? updated : item,
    )
    drafts[provider.key] = {
      enabled: updated.enabled,
      timeoutSeconds: String(updated.timeout_seconds),
      rateLimit: String(updated.rate_limit_per_minute),
      cacheTtl: String(updated.cache_ttl_seconds),
    }
    message.success(`${provider.name} 配置已保存`)
  } catch (err) {
    actionError.value = err
  } finally {
    savingKey.value = null
  }
}

async function test(provider: ExternalProviderInfo): Promise<void> {
  actionError.value = null
  testingKey.value = provider.key
  delete testResults[provider.key]
  try {
    const result = await externalApi.testProvider(provider.key)
    testResults[provider.key] = result
    message[result.ok ? 'success' : 'warning'](
      result.ok ? `${provider.name} 连接测试成功` : `${provider.name} 连接测试失败`,
    )
    const refreshed = await externalApi.providers()
    providers.value = refreshed
    const current = refreshed.find((item) => item.key === provider.key)
    if (current && drafts[provider.key]) {
      drafts[provider.key].enabled = current.enabled
    }
  } catch (err) {
    actionError.value = err
  } finally {
    testingKey.value = null
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="ps-stack" style="gap: 12px">
    <NAlert type="info" :bordered="false">
      外部物料 Provider 是可选的增强功能。API 凭据只从服务端环境变量或受保护密钥文件读取，
      不会在浏览器、API 响应、日志或数据库中保存明文。Provider 不可用时仍可手工建档、编辑、库存、
      BOM、采购与导入导出。
    </NAlert>
    <ErrorAlert :error="error" title="外部 Provider 配置加载失败" />
    <ErrorAlert :error="actionError" title="外部 Provider 操作失败" />
    <div v-if="loading && !providers.length" class="ps-empty"><NSpin size="small" /> 加载中…</div>
    <div v-for="provider in providers" :key="provider.key" class="ps-card">
      <div class="ps-section-title">
        <span>
          {{ provider.name }}
          <span class="ps-muted ps-mono">{{ provider.key }}</span>
        </span>
        <span class="ps-actions">
          <NButton size="small" @click="load">刷新</NButton>
          <NButton
            size="small"
            :loading="testingKey === provider.key"
            @click="test(provider)"
          >
            连接测试
          </NButton>
          <NButton
            size="small"
            type="primary"
            :loading="savingKey === provider.key"
            @click="save(provider)"
          >
            保存配置
          </NButton>
        </span>
      </div>
      <p class="ps-muted">{{ provider.description }}</p>
      <div class="ps-form-grid" style="margin-top: 10px">
        <div class="ps-field">
          <span class="ps-field-label">状态</span>
          <div class="ps-actions">
            <span>
              <NTag
                size="small"
                :type="provider.available ? 'success' : 'warning'"
                :bordered="false"
              >
                {{ provider.available ? '可用' : provider.configured ? '已禁用' : '未配置凭据' }}
              </NTag>
            </span>
            <span v-if="provider.credential_source" class="ps-muted">
              凭据来源：{{ provider.credential_source === 'file' ? '密钥文件' : '环境变量' }}
            </span>
          </div>
        </div>
        <div class="ps-field">
          <span class="ps-field-label">启用</span>
          <div>
            <NCheckbox
              v-model:checked="drafts[provider.key].enabled"
              :disabled="!provider.configured && !drafts[provider.key]?.enabled"
            >
              启用该 Provider
            </NCheckbox>
          </div>
          <span v-if="!provider.configured" class="ps-muted">
            未配置凭据时不能启用；请先在服务端配置下列变量。
          </span>
        </div>
        <div class="ps-field">
          <span class="ps-field-label">请求超时（秒，1–60）</span>
          <NInput v-model:value="drafts[provider.key].timeoutSeconds" placeholder="15" />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">每分钟本机请求上限（1–600）</span>
          <NInput v-model:value="drafts[provider.key].rateLimit" placeholder="60" />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">响应缓存 TTL（秒，0–86400）</span>
          <NInput v-model:value="drafts[provider.key].cacheTtl" placeholder="600" />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">连接超时</span>
          <span class="ps-muted">{{ provider.connect_timeout_seconds }} 秒</span>
        </div>
      </div>
      <div class="ps-hint-box" style="margin-top: 10px">
        <div class="ps-strong">服务端凭据配置项（只展示变量名，不展示值）</div>
        <div v-for="name in provider.required_configuration" :key="name" class="ps-mono">
          <span class="ps-mono">{{ name }}</span>
        </div>
        <div class="ps-muted" style="margin-top: 6px">
          支持能力：{{ provider.capabilities.join('、') }}。数据来源为供应商官方 API；不会保存价格、币种或成本。
        </div>
      </div>
      <div v-if="provider.last_success_at || provider.last_error_at" class="ps-hint-box" style="margin-top: 10px">
        <div v-if="provider.last_success_at">
          最近成功：{{ formatDateTime(provider.last_success_at) }}
        </div>
        <div v-if="provider.last_error_at">
          最近错误：{{ formatDateTime(provider.last_error_at) }} ·
          <span class="ps-mono">{{ provider.last_error_code ?? 'error' }}</span>
          · {{ provider.last_error_message ?? '无详情' }}
        </div>
      </div>
      <NAlert
        v-if="testResults[provider.key]"
        :type="testResults[provider.key].ok ? 'success' : 'warning'"
        :bordered="false"
        style="margin-top: 10px"
      >
        连接测试：{{ testResults[provider.key].message }}
        （{{ testResults[provider.key].latency_ms }} ms
        <span v-if="testResults[provider.key].candidates_found !== null">
          ，返回 {{ testResults[provider.key].candidates_found }} 条
        </span>）
        <span v-if="testResults[provider.key].code" class="ps-mono">
          · {{ testResults[provider.key].code }}
        </span>
      </NAlert>
      <div v-if="provider.available" class="ps-muted" style="margin-top: 8px">
        Provider 可用时，可在物料新建/详情页查询外部候选并人工确认后应用。
      </div>
    </div>
  </div>
</template>
