<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { NAlert, NButton, NInput, NSpin, NSwitch, NTag, useMessage } from 'naive-ui'

import { aiApi } from '@/api/endpoints'
import type { AiConnectionTestResult, AiJobView, AiProviderInfo } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { formatDateTime } from '@/utils/format'

const message = useMessage()
const info = ref<AiProviderInfo | null>(null)
const jobs = ref<AiJobView[]>([])
const loading = ref(false)
const error = ref<unknown>(null)
const saving = ref(false)
const testing = ref(false)
const testResult = ref<AiConnectionTestResult | null>(null)
const form = reactive({
  enabled: false,
  task_models: {} as Record<string, string>,
  data_policy: '',
})

const taskLabels: Record<string, string> = {
  part_candidate: '智能建档',
  extraction: 'Datasheet 解析',
  search: '自然语言搜索',
  comparison: '比较摘要',
}

const jobStatusLabels: Record<string, string> = {
  queued: '排队中',
  running: '运行中',
  completed: '已完成',
  failed: '失败',
}

const enabled = computed({
  get: () => form.enabled,
  set: (value: boolean) => {
    form.enabled = value
  },
})

function applyInfo(value: AiProviderInfo): void {
  info.value = value
  form.enabled = value.enabled
  form.data_policy = value.data_policy
  form.task_models = Object.fromEntries(
    Object.entries(value.task_models ?? {}).map(([task, model]) => [task, model ]),
  )
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const [config, jobPage] = await Promise.all([
      aiApi.config(),
      aiApi.jobs({ page: 1, page_size: 8 }),
    ])
    applyInfo(config)
    jobs.value = jobPage.items
  } catch (err) {
    error.value = err
  } finally {
    loading.value = false
  }
}

async function save(): Promise<void> {
  saving.value = true
  error.value = null
  try {
    const task_models: Record<string, string> = {}
    for (const [task, model] of Object.entries(form.task_models)) {
      if (model.trim()) task_models[task] = model.trim()
    }
    const updated = await aiApi.updateConfig({
      enabled: form.enabled,
      task_models,
      data_policy: form.data_policy,
    })
    applyInfo(updated)
    message.success('AI 配置已保存')
  } catch (err) {
    error.value = err
  } finally {
    saving.value = false
  }
}

async function test(): Promise<void> {
  testing.value = true
  testResult.value = null
  try {
    testResult.value = await aiApi.testConnection()
    if (testResult.value.ok) message.success('AI 连接测试成功')
    else message.warning('AI 连接测试失败，请查看结果')
    await load()
  } catch (err) {
    error.value = err
  } finally {
    testing.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <div class="ps-stack" style="gap: 14px">
    <ErrorAlert :error="error" title="AI 配置操作失败" />
    <div v-if="loading && !info" class="ps-empty">加载中…</div>
    <template v-if="info">
      <NAlert type="info" :bordered="false">
        凭据（API Base / API Key / 模型）只由服务端环境变量或受保护文件管理。这里仅配置启用状态、任务模型路由和数据处理说明。
        {{ info.configured ? '当前服务端凭据已配置。' : '当前服务端凭据未配置，AI 功能无法调用。' }}
      </NAlert>
      <div class="ps-row" style="gap: 12px; flex-wrap: wrap">
        <NTag :type="info.configured ? 'success' : 'warning'" :bordered="false">
          {{ info.configured ? 'Provider 已配置' : 'Provider 未配置' }}
        </NTag>
        <NTag :type="info.enabled ? 'success' : 'default'" :bordered="false">
          {{ info.enabled ? 'AI 全局启用' : 'AI 全局关闭' }}
        </NTag>
        <NTag :bordered="false">模型：{{ info.default_model ?? '未配置' }}</NTag>
        <NTag :bordered="false">API Key：{{ info.api_key_configured ? '已配置' : '未配置' }}</NTag>
      </div>
      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label">全局启用</label>
          <NSwitch v-model:value="enabled" />
          <span class="ps-muted">关闭后核心业务不受影响，AI 任务会被拒绝。</span>
        </div>
        <div class="ps-field">
          <label class="ps-field-label">API Base（只读）</label>
          <NInput :value="info.api_base ?? '未配置'" readonly />
        </div>
      </div>
      <div class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr>
              <th>任务</th>
              <th>任务模型（留空使用默认模型）</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="task in Object.keys(taskLabels)" :key="task">
              <td>{{ taskLabels[task] }}<div class="ps-muted ps-mono">{{ task }}</div></td>
              <td>
                <NInput
                  v-model:value="form.task_models[task]"
                  :placeholder="info.default_model ?? '使用服务端默认模型'"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="ps-field">
        <label class="ps-field-label">数据处理策略（会展示给用户确认外部发送）</label>
        <NInput
          v-model:value="form.data_policy"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 5 }"
        />
      </div>
      <div class="ps-actions">
        <NButton type="primary" :loading="saving" @click="save">保存 AI 配置</NButton>
        <NButton :loading="testing" :disabled="!info.configured" @click="test">连接测试</NButton>
        <span class="ps-muted">连接测试会调用已配置模型，不验证供应商业务数据。</span>
      </div>
      <NAlert v-if="testResult" :type="testResult.ok ? 'success' : 'error'" :bordered="false">
        {{ testResult.ok ? '连接成功' : `连接失败：${testResult.code ?? ''} ${testResult.message ?? ''}` }}
        <template v-if="testResult.latency_ms !== null && testResult.latency_ms !== undefined">
          · {{ testResult.latency_ms }} ms
        </template>
      </NAlert>
      <div class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr><th>能力</th><th>状态</th></tr>
          </thead>
          <tbody>
            <tr v-for="(value, key) in info.capabilities" :key="key">
              <td class="ps-mono">{{ key }}</td>
              <td><NTag size="small" :type="value ? 'success' : 'default'" :bordered="false">{{ value ? '支持' : '未启用' }}</NTag></td>
            </tr>
          </tbody>
        </table>
      </div>
      <NAlert v-for="note in info.notes" :key="note" type="info" :bordered="false">{{ note }}</NAlert>
      <div>
        <div class="ps-section-title">最近 AI 调用</div>
        <div v-if="jobs.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr><th>时间</th><th>任务</th><th>状态</th><th>模型</th><th>错误</th><th>Token</th></tr>
            </thead>
            <tbody>
              <tr v-for="job in jobs" :key="job.id">
                <td>{{ formatDateTime(job.created_at) }}</td>
                <td>{{ job.kind }}<div class="ps-muted ps-mono">{{ job.id }}</div></td>
                <td>
                  <NTag size="small" :bordered="false" :type="job.status === 'completed' ? 'success' : job.status === 'failed' ? 'error' : 'warning'">
                    {{ job.status === 'completed' ? '已完成' : job.status === 'failed' ? '失败' : job.status === 'running' ? '运行中' : '排队中' }}
                  </NTag>
                </td>
                <td>{{ job.model ?? '—' }}</td>
                <td class="ps-wrap">{{ job.error_message ?? job.error_code ?? '—' }}</td>
                <td>{{ job.usage?.['total_tokens'] ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-muted">暂无 AI 调用记录。</div>
      </div>
    </template>
  </div>
</template>
