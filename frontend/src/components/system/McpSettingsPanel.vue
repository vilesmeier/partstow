<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { NAlert, NButton, NInput, NSpin, NSwitch, NTag, useMessage } from 'naive-ui'

import { mcpApi } from '@/api/endpoints'
import type { McpStatusView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { formatDateTime } from '@/utils/format'

const message = useMessage()
const status = ref<McpStatusView | null>(null)
const loading = ref(false)
const saving = ref(false)
const error = ref<unknown>(null)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    status.value = await mcpApi.status()
  } catch (err) {
    error.value = err
  } finally {
    loading.value = false
  }
}

async function toggle(value: boolean): Promise<void> {
  saving.value = true
  error.value = null
  try {
    status.value = await mcpApi.update(value)
    message.success(value ? 'MCP 服务已启用' : 'MCP 服务已停用')
  } catch (err) {
    error.value = err
  } finally {
    saving.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <div class="ps-stack" style="gap: 14px">
    <ErrorAlert :error="error" title="MCP 配置操作失败" />
    <div v-if="loading && !status" class="ps-empty">加载中…</div>
    <template v-if="status">
      <NAlert :type="status.enabled ? 'success' : 'warning'" :bordered="false">
        MCP 默认关闭。启用后使用 PartStow API Token（Authorization: Bearer）访问；不会开放匿名访问，也不提供任何写入工具。
      </NAlert>
      <div class="ps-row" style="gap: 12px; flex-wrap: wrap">
        <div>
          <div class="ps-field-label">启用 MCP 服务</div>
          <NSwitch :value="status.enabled" :loading="saving" @update:value="toggle" />
        </div>
        <NTag :type="status.enabled ? 'success' : 'default'" :bordered="false">
          {{ status.enabled ? '已启用' : '已停用' }}
        </NTag>
        <NTag :bordered="false">传输：{{ status.transport }}</NTag>
        <NTag :bordered="false">环境默认：{{ status.environment_default_enabled ? '启用' : '关闭' }}</NTag>
      </div>
      <div class="ps-field">
        <label class="ps-field-label">MCP 端点</label>
        <NInput :value="status.endpoint" readonly />
      </div>
      <div class="ps-field">
        <label class="ps-field-label">鉴权方式</label>
        <NInput :value="status.authentication" readonly />
        <span class="ps-muted">{{ status.oauth_note }}</span>
      </div>
      <div class="ps-grid-cards">
        <div class="ps-stat"><div class="ps-stat-label">只读 Tools</div><div class="ps-stat-value">{{ status.tools.length }}</div></div>
        <div class="ps-stat"><div class="ps-stat-label">Resources</div><div class="ps-stat-value">{{ status.resources.length }}</div></div>
        <div class="ps-stat"><div class="ps-stat-label">Prompts</div><div class="ps-stat-value">{{ status.prompts.length }}</div></div>
        <div class="ps-stat"><div class="ps-stat-label">每分钟限流</div><div class="ps-stat-value">{{ status.limits['rate_limit_per_minute'] }}</div></div>
        <div class="ps-stat"><div class="ps-stat-label">最大并发</div><div class="ps-stat-value">{{ status.limits['max_concurrency'] }}</div></div>
        <div class="ps-stat"><div class="ps-stat-label">请求体上限</div><div class="ps-stat-value">{{ status.limits['max_request_body_bytes'] }}</div></div>
      </div>
      <div>
        <div class="ps-section-title">可用 Tools（只读）</div>
        <div class="ps-table-wrap">
          <table class="ps-table">
            <thead><tr><th>名称</th><th>所需 Scope</th><th>说明</th></tr></thead>
            <tbody>
              <tr v-for="tool in status.tools" :key="tool.name">
                <td class="ps-mono">{{ tool.name }}</td>
                <td class="ps-mono">{{ tool.scope }}</td>
                <td>{{ tool.description }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <div>
        <div class="ps-section-title">Resources 与 Prompts</div>
        <div class="ps-table-wrap">
          <table class="ps-table">
            <thead><tr><th>类型</th><th>名称 / URI</th><th>说明</th></tr></thead>
            <tbody>
              <tr v-for="resource in status.resources" :key="`r-${resource.uri}`">
                <td>Resource（{{ resource.scope }}）</td>
                <td class="ps-mono">{{ resource.uri }}</td>
                <td>{{ resource.description }}</td>
              </tr>
              <tr v-for="prompt in status.prompts" :key="`p-${prompt.name}`">
                <td>Prompt</td>
                <td class="ps-mono">{{ prompt.name }}</td>
                <td>{{ prompt.description }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <div>
        <div class="ps-section-title">最近 MCP 审计</div>
        <div v-if="status.recent_audit.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead><tr><th>时间</th><th>动作</th><th>对象</th><th>结果</th><th>操作者</th></tr></thead>
            <tbody>
              <tr v-for="audit in status.recent_audit" :key="audit.id">
                <td>{{ formatDateTime(audit.occurred_at) }}</td>
                <td class="ps-mono">{{ audit.action }}</td>
                <td>{{ audit.target_id ?? '—' }}</td>
                <td>
                  <NTag size="small" :type="audit.result === 'success' ? 'success' : 'error'" :bordered="false">
                    {{ audit.result }}
                  </NTag>
                </td>
                <td class="ps-mono">{{ audit.actor_id ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-muted">暂无 MCP 调用审计。</div>
      </div>
      <div class="ps-actions">
        <NButton :loading="loading" @click="load">刷新</NButton>
      </div>
    </template>
  </div>
</template>
