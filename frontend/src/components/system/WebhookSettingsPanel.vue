<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  NAlert,
  NButton,
  NInput,
  NInputNumber,
  NModal,
  NPagination,
  NSelect,
  NSwitch,
  NTag,
  useDialog,
  useMessage,
} from 'naive-ui'

import { webhooksApi } from '@/api/endpoints'
import type {
  WebhookDeliveryView,
  WebhookEventTypeView,
  WebhookSubscriptionView,
  WebhookTestResult,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime } from '@/utils/format'

const message = useMessage()
const dialog = useDialog()
const auth = useAuthStore()

const subscriptions = ref<WebhookSubscriptionView[]>([])
const events = ref<WebhookEventTypeView[]>([])
const deliveries = ref<WebhookDeliveryView[]>([])
const deliveryTotal = ref(0)
const deliveryPage = ref(1)
const deliveryStatus = ref<string | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)
const saving = ref(false)
const modalOpen = ref(false)
const editingId = ref<string | null>(null)
const modalError = ref<unknown>(null)
const secretDisplay = ref<string | null>(null)
const secretWarning = ref('')
const testingId = ref<string | null>(null)
const testResult = ref<WebhookTestResult | null>(null)

const form = reactive({
  name: '',
  url: '',
  event_types: [] as string[],
  category_id: '',
  manufacturer_id: '',
  part_id: '',
  project_id: '',
  secret: '',
  timeout_seconds: 10,
  max_attempts: 5,
  retry_backoff_seconds: 30,
  enabled: true,
})

const canManage = computed(() => auth.hasPermission('system.admin'))
const eventOptions = computed(() =>
  events.value.map((event) => ({ label: `${event.name} · ${event.description}`, value: event.name })),
)
const statusOptions = [
  { label: '待发送', value: 'pending' },
  { label: '处理中', value: 'processing' },
  { label: '成功', value: 'success' },
  { label: '失败', value: 'failed' },
]

const statusTypes: Record<string, 'default' | 'warning' | 'success' | 'error'> = {
  pending: 'warning',
  processing: 'warning',
  success: 'success',
  failed: 'error',
}

function resetForm(): void {
  form.name = ''
  form.url = ''
  form.event_types = []
  form.category_id = ''
  form.manufacturer_id = ''
  form.part_id = ''
  form.project_id = ''
  form.secret = ''
  form.timeout_seconds = 10
  form.max_attempts = 5
  form.retry_backoff_seconds = 30
  form.enabled = true
}

function openCreate(): void {
  editingId.value = null
  modalError.value = null
  resetForm()
  modalOpen.value = true
}

function openEdit(row: WebhookSubscriptionView): void {
  editingId.value = row.id
  modalError.value = null
  form.name = row.name
  form.url = row.url
  form.event_types = [...row.event_types]
  form.category_id = row.filter.category_id ?? ''
  form.manufacturer_id = row.filter.manufacturer_id ?? ''
  form.part_id = row.filter.part_id ?? ''
  form.project_id = row.filter.project_id ?? ''
  form.secret = ''
  form.timeout_seconds = row.timeout_seconds
  form.max_attempts = row.max_attempts
  form.retry_backoff_seconds = row.retry_backoff_seconds
  form.enabled = row.enabled
  modalOpen.value = true
}

function buildFilter(): Record<string, string> | undefined {
  const filter: Record<string, string> = {}
  if (form.category_id.trim()) filter.category_id = form.category_id.trim()
  if (form.manufacturer_id.trim()) filter.manufacturer_id = form.manufacturer_id.trim()
  if (form.part_id.trim()) filter.part_id = form.part_id.trim()
  if (form.project_id.trim()) filter.project_id = form.project_id.trim()
  return Object.keys(filter).length ? filter : undefined
}

async function loadSubscriptions(): Promise<void> {
  subscriptions.value = await webhooksApi.list()
}

async function loadDeliveries(page = deliveryPage.value): Promise<void> {
  const result = await webhooksApi.deliveries({
    page,
    page_size: 20,
    status: deliveryStatus.value ?? undefined,
  })
  deliveries.value = result.items
  deliveryTotal.value = result.total
  deliveryPage.value = result.page
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const [eventList] = await Promise.all([
      webhooksApi.events(),
      loadSubscriptions(),
      loadDeliveries(1),
    ])
    events.value = eventList
  } catch (err) {
    error.value = err
  } finally {
    loading.value = false
  }
}

async function save(): Promise<void> {
  if (!form.name.trim() || !form.url.trim() || !form.event_types.length) {
    message.warning('请填写订阅名称、接收端 URL 并选择事件')
    return
  }
  saving.value = true
  modalError.value = null
  try {
    const payload = {
      name: form.name.trim(),
      url: form.url.trim(),
      event_types: form.event_types,
      filter: buildFilter(),
      timeout_seconds: form.timeout_seconds,
      max_attempts: form.max_attempts,
      retry_backoff_seconds: form.retry_backoff_seconds,
      enabled: form.enabled,
    }
    if (editingId.value) {
      await webhooksApi.update(editingId.value, {
        ...payload,
        ...(form.secret ? { secret: form.secret } : {}),
      })
      message.success('Webhook 订阅已更新')
    } else {
      const created = await webhooksApi.create({
        ...payload,
        ...(form.secret ? { secret: form.secret } : {}),
      })
      secretDisplay.value = created.secret
      secretWarning.value = created.warning
      message.success('Webhook 订阅已创建')
    }
    modalOpen.value = false
    await loadSubscriptions()
  } catch (err) {
    modalError.value = err
  } finally {
    saving.value = false
  }
}

function toggleEnabled(row: WebhookSubscriptionView, enabled: boolean): void {
  void (async () => {
    try {
      await webhooksApi.update(row.id, { enabled })
      await loadSubscriptions()
    } catch (err) {
      error.value = err
    }
  })()
}

function remove(row: WebhookSubscriptionView): void {
  dialog.warning({
    title: '删除 Webhook 订阅',
    content: `确认删除“${row.name}”？历史投递记录会随之删除，接收端将不再收到事件。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await webhooksApi.remove(row.id)
        message.success('订阅已删除')
        await Promise.all([loadSubscriptions(), loadDeliveries(1)])
      } catch (err) {
        error.value = err
      }
    },
  })
}

async function rotate(row: WebhookSubscriptionView): Promise<void> {
  try {
    const result = await webhooksApi.rotateSecret(row.id)
    secretDisplay.value = result.secret
    secretWarning.value = result.warning
    message.success('签名密钥已轮换，请立即更新接收端')
    await loadSubscriptions()
  } catch (err) {
    error.value = err
  }
}

async function test(row: WebhookSubscriptionView): Promise<void> {
  testingId.value = row.id
  testResult.value = null
  try {
    testResult.value = await webhooksApi.test(row.id)
    if (testResult.value.ok) message.success('测试投递成功')
    else message.warning('测试投递失败，请查看投递历史')
    await loadDeliveries(1)
  } catch (err) {
    error.value = err
  } finally {
    testingId.value = null
  }
}

async function retry(row: WebhookDeliveryView): Promise<void> {
  try {
    await webhooksApi.retryDelivery(row.id)
    message.success('已重新排队')
    await loadDeliveries()
  } catch (err) {
    error.value = err
  }
}

function onDeliveryStatus(value: string | null): void {
  deliveryStatus.value = value
  void loadDeliveries(1)
}

onMounted(() => void load())
</script>

<template>
  <div class="ps-stack" style="gap: 14px">
    <ErrorAlert :error="error" title="Webhook 操作失败" />
    <NAlert type="info" :bordered="false">
      本版本实现出站 Webhook（PartStow → 接收端）。投递采用事务型 Outbox、HMAC-SHA256 签名与有限重试；签名验证方式：HMAC(secret, timestamp + "." + 原始请求体)，请求头包含
      X-PartStow-Signature、X-PartStow-Timestamp、X-PartStow-Event-Id 与 X-PartStow-Event-Type。
    </NAlert>
    <div class="ps-row" style="gap: 10px">
      <NButton v-if="canManage" type="primary" @click="openCreate">新建订阅</NButton>
      <NButton :loading="loading" @click="load">刷新</NButton>
      <span class="ps-muted">订阅和密钥仅系统管理员可管理；URL 协议、端口与地址受服务端 SSRF 策略限制。</span>
    </div>
    <NAlert v-if="secretDisplay" type="warning" :bordered="false" closable @close="secretDisplay = null">
      <div>{{ secretWarning }}</div>
      <NInput :value="secretDisplay" readonly style="margin-top: 8px" />
    </NAlert>
    <NAlert v-if="testResult" :type="testResult.ok ? 'success' : 'error'" :bordered="false">
      {{
        testResult.ok
          ? `测试投递成功（HTTP ${testResult.status_code ?? '—'}，${testResult.latency_ms} ms）`
          : `测试投递失败：${testResult.error ?? '未知错误'}`
      }}
      · 事件 ID <span class="ps-mono">{{ testResult.event_id }}</span>
    </NAlert>
    <div v-if="subscriptions.length" class="ps-table-wrap">
      <table class="ps-table">
        <thead>
          <tr><th>名称</th><th>URL</th><th>事件</th><th>过滤</th><th>重试</th><th>启用</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in subscriptions" :key="row.id">
            <td>{{ row.name }}<div class="ps-muted">密钥 {{ row.has_secret ? '已配置（不显示）' : '未配置' }}</div></td>
            <td class="ps-wrap ps-mono">{{ row.url }}</td>
            <td class="ps-wrap">{{ row.event_types.join(', ') }}</td>
            <td class="ps-wrap">
              <span v-if="row.filter.category_id">分类 {{ row.filter.category_id }}<br></span>
              <span v-if="row.filter.manufacturer_id">制造商 {{ row.filter.manufacturer_id }}<br></span>
              <span v-if="row.filter.part_id">物料 {{ row.filter.part_id }}<br></span>
              <span v-if="row.filter.project_id">项目 {{ row.filter.project_id }}</span>
              <span v-if="!row.filter.category_id && !row.filter.manufacturer_id && !row.filter.part_id && !row.filter.project_id" class="ps-muted">全部</span>
            </td>
            <td>{{ row.max_attempts }} 次 / 退避 {{ row.retry_backoff_seconds }}s / 超时 {{ row.timeout_seconds }}s</td>
            <td><NSwitch :value="row.enabled" @update:value="(value: boolean) => toggleEnabled(row, value)" /></td>
            <td>
              <div class="ps-row" style="gap: 4px; flex-wrap: wrap">
                <NButton size="tiny" @click="openEdit(row)">编辑</NButton>
                <NButton size="tiny" :loading="testingId === row.id" @click="test(row)">测试投递</NButton>
                <NButton size="tiny" @click="rotate(row)">轮换密钥</NButton>
                <NButton size="tiny" type="error" @click="remove(row)">删除</NButton>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-else-if="!loading" class="ps-empty">尚未配置 Webhook 订阅。</div>

    <div>
      <div class="ps-section-title">投递历史</div>
      <div class="ps-filters">
        <div class="ps-field">
          <label class="ps-field-label">状态</label>
          <NSelect
            :value="deliveryStatus"
            :options="statusOptions"
            placeholder="全部状态"
            clearable
            @update:value="(value: string | null) => onDeliveryStatus(value)"
          />
        </div>
      </div>
      <div v-if="deliveries.length" class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr><th>创建时间</th><th>事件</th><th>订阅</th><th>状态</th><th>尝试</th><th>HTTP</th><th>错误</th><th>下次重试</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in deliveries" :key="row.id">
              <td>{{ formatDateTime(row.created_at) }}</td>
              <td>{{ row.event_type }}<div class="ps-muted ps-mono">{{ row.event_id }}</div></td>
              <td>{{ row.subscription_name }}</td>
              <td><NTag size="small" :bordered="false" :type="statusTypes[row.status] ?? 'default'">{{ row.status }}</NTag></td>
              <td>{{ row.attempt_count }}</td>
              <td>{{ row.last_status_code ?? '—' }}</td>
              <td class="ps-wrap">{{ row.last_error ?? '—' }}</td>
              <td>{{ row.next_attempt_at ? formatDateTime(row.next_attempt_at) : '—' }}</td>
              <td>
                <NButton v-if="row.status === 'failed'" size="tiny" @click="retry(row)">手工重发</NButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="ps-muted">暂无投递记录。</div>
      <div v-if="deliveryTotal > 20" style="margin-top: 10px">
        <NPagination
          :page="deliveryPage"
          :page-size="20"
          :item-count="deliveryTotal"
          @update:page="(page: number) => loadDeliveries(page)"
        />
      </div>
    </div>

    <NModal
      v-model:show="modalOpen"
      preset="card"
      :title="editingId ? '编辑 Webhook 订阅' : '新建 Webhook 订阅'"
      :style="{ width: 'min(720px, calc(100vw - 24px))' }"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="modalError" title="保存 Webhook 失败" />
        <div class="ps-form-grid">
          <div class="ps-field">
            <label class="ps-field-label">订阅名称</label>
            <NInput v-model:value="form.name" placeholder="例如：项目通知" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">接收端 URL（http/https）</label>
            <NInput v-model:value="form.url" placeholder="https://notify.example.com/hook" />
          </div>
          <div class="ps-field ps-span-2">
            <label class="ps-field-label">订阅事件</label>
            <NSelect v-model:value="form.event_types" multiple :options="eventOptions" placeholder="选择事件" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">分类过滤 ID（可选）</label>
            <NInput v-model:value="form.category_id" placeholder="分类 UUID" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">制造商过滤 ID（可选）</label>
            <NInput v-model:value="form.manufacturer_id" placeholder="制造商 UUID" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">物料过滤 ID（可选）</label>
            <NInput v-model:value="form.part_id" placeholder="物料 UUID" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">项目过滤 ID（可选）</label>
            <NInput v-model:value="form.project_id" placeholder="项目 UUID" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">签名密钥（留空自动生成；编辑时留空表示不修改）</label>
            <NInput v-model:value="form.secret" type="password" show-password-on="click" placeholder="至少 8 个字符" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">启用</label>
            <NSwitch v-model:value="form.enabled" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">超时（秒，1-60）</label>
            <NInputNumber v-model:value="form.timeout_seconds" :min="1" :max="60" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">最大尝试次数（1-20）</label>
            <NInputNumber v-model:value="form.max_attempts" :min="1" :max="20" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">初始退避（秒，0-3600）</label>
            <NInputNumber v-model:value="form.retry_backoff_seconds" :min="0" :max="3600" />
          </div>
        </div>
        <div class="ps-actions">
          <NButton type="primary" :loading="saving" @click="save">保存</NButton>
          <NButton @click="modalOpen = false">取消</NButton>
          <span class="ps-muted">过滤条件需匹配事件的业务字段；未配置过滤时接收全部订阅事件。</span>
        </div>
      </div>
    </NModal>
  </div>
</template>
