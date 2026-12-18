<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NAlert,
  NButton,
  NInput,
  NModal,
  NSelect,
  NSpin,
  NTag,
  useDialog,
  useMessage,
} from 'naive-ui'

import { apiTokensApi, systemApi } from '@/api/endpoints'
import type {
  ApiScopeInfo,
  ApiTokenCreate,
  ApiTokenCreated,
  ApiTokenView,
  UserView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'
import { useMetaStore } from '@/stores/meta'
import { formatDateTime } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    adminMode?: boolean
  }>(),
  { adminMode: false },
)

const auth = useAuthStore()
const meta = useMetaStore()
const dialog = useDialog()
const message = useMessage()

const tokens = ref<ApiTokenView[]>([])
const loading = ref(false)
const error = ref<unknown>(null)
const loaded = ref(false)
const users = ref<UserView[]>([])
const usersError = ref<unknown>(null)

const createError = ref<unknown>(null)
const creating = ref(false)
const form = reactive({
  name: '',
  scopes: [] as string[],
  expiresInDays: 90,
  userId: '' as string,
})
const createdToken = ref<ApiTokenCreated | null>(null)
const tokenModalOpen = ref(false)

const expiryOptions = [
  { label: '永不过期', value: 0 },
  { label: '30 天', value: 30 },
  { label: '90 天', value: 90 },
  { label: '365 天', value: 365 },
  { label: '730 天', value: 730 },
]

const origin = computed(() => (typeof window === 'undefined' ? '' : window.location.origin))

const scopeList = computed<ApiScopeInfo[]>(() => {
  const fromMeta = meta.meta?.api_scopes ?? []
  if (fromMeta.length) return fromMeta
  return [
    { name: 'materials:read', description: '读取物料与目录' },
    { name: 'materials:write', description: '修改物料与目录' },
    { name: 'inventory:read', description: '读取库存与流水' },
    { name: 'inventory:write', description: '执行库存操作' },
    { name: 'projects:read', description: '读取项目与 BOM' },
    { name: 'projects:write', description: '修改项目与 BOM' },
    { name: 'purchase:read', description: '读取采购与收货' },
    { name: 'purchase:write', description: '修改采购与收货' },
    { name: 'attachments:read', description: '读取附件' },
    { name: 'attachments:write', description: '修改附件' },
    { name: 'data:import', description: '导入数据' },
    { name: 'data:export', description: '导出数据' },
  ]
})

const userOptions = computed(() => {
  const options = users.value.map((user) => ({
    label: `${user.display_name}（${user.username}）${user.status === 'active' ? '' : ' · 已禁用'}`,
    value: user.id,
    disabled: user.status !== 'active',
  }))
  if (!options.some((option) => option.value === auth.user?.id) && auth.user) {
    options.unshift({
      label: `${auth.user.display_name}（${auth.user.username}）`,
      value: auth.user.id,
      disabled: false,
    })
  }
  return options
})

const statusMeta: Record<string, { label: string; type: 'success' | 'warning' | 'error' }> = {
  active: { label: '有效', type: 'success' },
  expired: { label: '已过期', type: 'warning' },
  revoked: { label: '已撤销', type: 'error' },
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    tokens.value = await apiTokensApi.list({ all: props.adminMode })
    loaded.value = true
  } catch (err) {
    error.value = err
    tokens.value = []
  } finally {
    loading.value = false
  }
}

async function loadUsers(): Promise<void> {
  if (!props.adminMode) {
    form.userId = auth.user?.id ?? ''
    return
  }
  try {
    const page = await systemApi.listUsers({ page: 1, page_size: 100, sort: 'username' })
    users.value = page.items
    usersError.value = null
  } catch (err) {
    usersError.value = err
    users.value = []
  }
  if (!form.userId) form.userId = auth.user?.id ?? ''
}

function resetCreateForm(): void {
  form.name = ''
  form.scopes = []
  form.expiresInDays = 90
  form.userId = auth.user?.id ?? ''
  createError.value = null
}

async function submitCreate(): Promise<void> {
  createError.value = null
  if (!form.name.trim()) {
    message.warning('请填写令牌名称')
    return
  }
  if (!form.scopes.length) {
    message.warning('请至少选择一个 Scope')
    return
  }
  const payload: ApiTokenCreate = {
    name: form.name.trim(),
    scopes: [...form.scopes],
    expires_in_days: form.expiresInDays === 0 ? null : form.expiresInDays,
  }
  if (props.adminMode && form.userId && form.userId !== auth.user?.id) {
    payload.user_id = form.userId
  }
  creating.value = true
  try {
    const result = await apiTokensApi.create(payload)
    createdToken.value = result
    tokenModalOpen.value = true
    resetCreateForm()
    await load()
  } catch (err) {
    createError.value = err
  } finally {
    creating.value = false
  }
}

function closeTokenModal(): void {
  tokenModalOpen.value = false
  createdToken.value = null
}

async function copyToken(): Promise<void> {
  const value = createdToken.value?.token
  if (!value) return
  try {
    await navigator.clipboard.writeText(value)
    message.success('令牌已复制到剪贴板')
  } catch {
    message.warning('无法自动复制，请手动选择令牌文本复制')
  }
}

function confirmRevoke(token: ApiTokenView): void {
  dialog.warning({
    title: '撤销 API 令牌',
    content: `撤销后“${token.name}”将立即失效，使用该令牌的程序化请求会被拒绝。此操作不可撤销。`,
    positiveText: '撤销',
    negativeText: '取消',
    onPositiveClick: async () => {
      createError.value = null
      try {
        await apiTokensApi.revoke(token.id)
        message.success('令牌已撤销')
        await load()
      } catch (err) {
        createError.value = err
      }
    },
  })
}

function selectReadScopes(): void {
  form.scopes = scopeList.value
    .map((scope) => scope.name)
    .filter((name) => name.endsWith(':read') || name === 'data:export')
}

function selectAllScopes(): void {
  form.scopes = scopeList.value.map((scope) => scope.name)
}

function clearScopes(): void {
  form.scopes = []
}

watch(
  () => props.adminMode,
  () => {
    void load()
    void loadUsers()
  },
)

onMounted(() => {
  void meta.ensureLoaded()
  void load()
  void loadUsers()
})
</script>

<template>
  <div class="ps-stack" style="gap: 12px">
    <ErrorAlert :error="usersError" title="用户列表加载失败" />
    <div class="ps-card">
      <div class="ps-section-title">
        <span>创建 API 令牌</span>
        <span class="ps-muted">
          令牌仅以 Bearer 方式使用，不替代 RBAC；有效权限 = 所属用户当前权限 ∩ Token Scope
        </span>
      </div>
      <ErrorAlert :error="createError" title="令牌操作失败" />
      <div class="ps-form-grid" style="margin-top: 8px">
        <div class="ps-field">
          <label class="ps-field-label" for="token-name">名称（必填）</label>
          <NInput
            :input-props="{ id: 'token-name' }"
            v-model:value="form.name"
            placeholder="例如 CI 导出脚本"
            :maxlength="100"
          />
        </div>
        <div v-if="adminMode" class="ps-field">
          <span class="ps-field-label">所属用户</span>
          <NSelect v-model:value="form.userId" :options="userOptions" filterable />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">有效期</span>
          <NSelect v-model:value="form.expiresInDays" :options="expiryOptions" />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">Scope 授权</span>
          <div class="ps-actions">
            <NButton size="small" @click="selectReadScopes">选择只读</NButton>
            <NButton size="small" @click="selectAllScopes">全选</NButton>
            <NButton size="small" @click="clearScopes">清空</NButton>
          </div>
        </div>
        <div class="ps-field ps-span-2">
          <div class="ps-scope-grid">
            <label
              v-for="scope in scopeList"
              :key="scope.name"
              class="ps-scope-option"
            >
              <input
                v-model="form.scopes"
                class="ps-checkbox"
                type="checkbox"
                :value="scope.name"
              >
              <span>
                <span class="ps-mono">{{ scope.name }}</span>
                <span class="ps-muted"> · {{ scope.description }}</span>
              </span>
            </label>
          </div>
        </div>
      </div>
      <div class="ps-actions" style="margin-top: 12px">
        <NButton type="primary" :loading="creating" @click="submitCreate">创建令牌</NButton>
        <span class="ps-muted">原始令牌只在创建成功后显示一次，服务端仅保存摘要。</span>
      </div>
    </div>

    <div class="ps-card">
      <div class="ps-section-title">
        <span>已有令牌</span>
        <div class="ps-actions">
          <NButton size="small" :loading="loading" @click="load">刷新</NButton>
        </div>
      </div>
      <ErrorAlert :error="error" title="令牌列表加载失败" />
      <div v-if="loading && !loaded" class="ps-empty"><NSpin size="small" /> 加载中…</div>
      <div v-else-if="!error && !tokens.length" class="ps-empty">尚未创建 API 令牌</div>
      <div v-else-if="tokens.length" class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr>
              <th>名称</th>
              <th>前缀</th>
              <th v-if="adminMode">所属用户</th>
              <th>Scope</th>
              <th>状态</th>
              <th>过期时间</th>
              <th>最近使用</th>
              <th>创建时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="token in tokens" :key="token.id">
              <td>{{ token.name }}</td>
              <td class="ps-mono">{{ token.token_prefix }}…</td>
              <td v-if="adminMode">{{ token.username }}</td>
              <td class="ps-wrap">
                <NTag
                  v-for="scope in token.scopes"
                  :key="scope"
                  size="small"
                  :bordered="false"
                  style="margin: 1px"
                >
                  {{ scope }}
                </NTag>
              </td>
              <td>
                <NTag
                  size="small"
                  :type="statusMeta[token.status]?.type ?? 'default'"
                  :bordered="false"
                >
                  {{ statusMeta[token.status]?.label ?? token.status }}
                </NTag>
              </td>
              <td>{{ token.expires_at ? formatDateTime(token.expires_at) : '永不过期' }}</td>
              <td>{{ token.last_used_at ? formatDateTime(token.last_used_at) : '从未使用' }}</td>
              <td>{{ formatDateTime(token.created_at) }}</td>
              <td>
                <NButton
                  size="small"
                  type="error"
                  secondary
                  :disabled="token.status === 'revoked'"
                  @click="confirmRevoke(token)"
                >
                  撤销
                </NButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="ps-card">
      <div class="ps-section-title">
        <span>API 调用示例</span>
        <span class="ps-muted">令牌不得放在 URL 查询参数中</span>
      </div>
      <pre class="ps-pre"># 设置环境变量（不要提交到代码仓库）
export PARTSTOW_TOKEN="pst_..."
export PARTSTOW_URL="{{ origin }}"

# 查询物料列表
curl -sS "$PARTSTOW_URL/api/v1/parts?page=1&page_size=20" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN"

# 执行入库（需要 inventory:write 与库存写权限）
curl -sS -X POST "$PARTSTOW_URL/api/v1/inventory/receive" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid)" \
  -d '{"part_id":"PART_UUID","location_id":"LOCATION_UUID","lot_code":"LOT-1","quantity":"10"}'

# 查询采购订单
curl -sS "$PARTSTOW_URL/api/v1/purchase-orders?page=1&page_size=20" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN"

# 导出物料 CSV（需要 data:export，实际上传 Cookie 会话或对应 Scope 的 Token）
curl -sS "$PARTSTOW_URL/api/v1/exports/parts?format=csv" \
  -H "Authorization: Bearer $PARTSTOW_TOKEN" -o parts.csv</pre>
      <div class="ps-muted">
        API Token 不能访问系统管理、用户、审计与令牌管理接口；库存、采购、附件和导入导出仍由服务端业务规则校验。
      </div>
    </div>

    <NModal
      v-model:show="tokenModalOpen"
      preset="card"
      title="请立即保存 API 令牌"
      :style="{ width: 'min(680px, calc(100vw - 24px))' }"
      :mask-closable="false"
      @after-leave="closeTokenModal"
    >
      <div v-if="createdToken" class="ps-stack" style="gap: 12px">
        <NAlert type="warning" :bordered="false">
          {{ createdToken.warning }} 关闭此窗口后将无法再次查看。
        </NAlert>
        <div class="ps-pre" style="word-break: break-all">{{ createdToken.token }}</div>
        <div class="ps-actions">
          <NButton type="primary" @click="copyToken">复制令牌</NButton>
          <span class="ps-muted">
            Scope：{{ createdToken.scopes.join('、') }} · 过期：
            {{ createdToken.expires_at ? formatDateTime(createdToken.expires_at) : '永不过期' }}
          </span>
        </div>
        <pre class="ps-pre">curl -sS "{{ origin }}/api/v1/parts" \
  -H "Authorization: Bearer {{ createdToken.token }}"</pre>
        <div class="ps-actions">
          <NButton @click="closeTokenModal">我已保存，关闭</NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
