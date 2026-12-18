<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NAutoComplete,
  NButton,
  NDatePicker,
  NInput,
  NModal,
  NPagination,
  NSelect,
  NTabPane,
  NTabs,
  useMessage,
} from 'naive-ui'

import { systemApi } from '@/api/endpoints'
import type {
  AuditLogView,
  RoleName,
  SystemStatus,
  UserView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import ApiTokensPanel from '@/components/system/ApiTokensPanel.vue'
import AiSettingsPanel from '@/components/system/AiSettingsPanel.vue'
import ExternalProviderSettings from '@/components/system/ExternalProviderSettings.vue'
import McpSettingsPanel from '@/components/system/McpSettingsPanel.vue'
import WebhookSettingsPanel from '@/components/system/WebhookSettingsPanel.vue'
import { useAuthStore } from '@/stores/auth'
import { useMetaStore } from '@/stores/meta'
import { formatDateTime, formatFileSize, roleLabel } from '@/utils/format'

type SystemTab =
  | 'status'
  | 'settings'
  | 'users'
  | 'audit'
  | 'external'
  | 'ai'
  | 'mcp'
  | 'webhooks'
  | 'tokens'

const auth = useAuthStore()
const meta = useMetaStore()
const message = useMessage()

const activeTab = ref<SystemTab>('status')

// ------------------------------------------------------------------ status & settings
const status = ref<SystemStatus | null>(null)
const statusLoading = ref(false)
const statusError = ref<unknown>(null)

const settingsError = ref<unknown>(null)
const savingSettings = ref(false)
const settingsForm = reactive<{
  timezone: string
  mappings: { group: string; role: RoleName }[]
}>({
  timezone: '',
  mappings: [],
})

const supportedTimezones = (() => {
  const intl = Intl as typeof Intl & { supportedValuesOf?: (key: string) => string[] }
  try {
    return typeof intl.supportedValuesOf === 'function' ? intl.supportedValuesOf('timeZone') : []
  } catch {
    return []
  }
})()

const timezoneOptions = computed(() =>
  supportedTimezones.map((zone) => ({ label: zone, value: zone })),
)

const roleOptions = computed(() => {
  const roles = meta.meta?.roles ?? []
  if (roles.length) {
    return roles.map((role) => ({
      label: `${roleLabel(role.name)}（${role.name}）`,
      value: role.name,
    }))
  }
  return (['Admin', 'Editor', 'Operator', 'Viewer'] as RoleName[]).map((role) => ({
    label: `${roleLabel(role)}（${role}）`,
    value: role,
  }))
})

const roleLabelList = ['Admin', 'Editor', 'Operator', 'Viewer']

function resetSettingsForm(data: SystemStatus): void {
  settingsForm.timezone = data.settings.timezone ?? ''
  settingsForm.mappings = Object.entries(data.settings.oidc_group_role_mappings ?? {}).map(
    ([group, role]) => ({
      group,
      role: (roleLabelList.includes(role) ? role : 'Viewer') as RoleName,
    }),
  )
}

async function loadStatus(): Promise<void> {
  statusLoading.value = true
  statusError.value = null
  try {
    const data = await systemApi.status()
    status.value = data
    resetSettingsForm(data)
  } catch (err) {
    statusError.value = err
  } finally {
    statusLoading.value = false
  }
}

function addMapping(): void {
  settingsForm.mappings.push({ group: '', role: 'Viewer' })
}

function removeMapping(index: number): void {
  settingsForm.mappings.splice(index, 1)
}

async function saveSettings(): Promise<void> {
  settingsError.value = null
  const timezone = settingsForm.timezone.trim()
  if (!timezone) {
    message.warning('请填写系统时区（IANA 名称）')
    return
  }
  const mapping: Record<string, RoleName> = {}
  const groups = new Set<string>()
  for (const row of settingsForm.mappings) {
    const group = row.group.trim()
    if (!group) {
      message.warning('OIDC 组名不能为空；如不需要该映射请移除该行')
      return
    }
    if (groups.has(group)) {
      message.warning(`OIDC 组名重复：${group}`)
      return
    }
    groups.add(group)
    mapping[group] = row.role
  }
  savingSettings.value = true
  try {
    const data = await systemApi.updateSettings({
      timezone,
      oidc_group_role_mappings: mapping,
    })
    status.value = data
    resetSettingsForm(data)
    message.success('系统设置已保存')
  } catch (err) {
    settingsError.value = err
  } finally {
    savingSettings.value = false
  }
}

// ------------------------------------------------------------------ users
const users = ref<UserView[]>([])
const usersTotal = ref(0)
const usersPage = ref(1)
const usersPageSize = ref(20)
const usersLoading = ref(false)
const usersError = ref<unknown>(null)
const usersLoaded = ref(false)
const userFilters = reactive({
  q: '',
  status: null as string | null,
})

const userModalOpen = ref(false)
const userModalError = ref<unknown>(null)
const userSubmitting = ref(false)
const editingUserId = ref<string | null>(null)
const userForm = reactive({
  username: '',
  display_name: '',
  password: '',
  role: 'Viewer' as RoleName,
  status: 'active' as 'active' | 'disabled',
})

const userStatusOptions = [
  { label: '启用', value: 'active' },
  { label: '停用', value: 'disabled' },
]

async function loadUsers(nextPage = usersPage.value): Promise<void> {
  usersLoading.value = true
  usersError.value = null
  try {
    const result = await systemApi.listUsers({
      page: nextPage,
      page_size: usersPageSize.value,
      q: userFilters.q.trim() || undefined,
      status: userFilters.status ?? undefined,
      sort: 'username',
    })
    users.value = result.items
    usersTotal.value = result.total
    usersPage.value = result.page
    usersLoaded.value = true
  } catch (err) {
    usersError.value = err
  } finally {
    usersLoading.value = false
  }
}

function searchUsers(): void {
  void loadUsers(1)
}

function resetUserFilters(): void {
  userFilters.q = ''
  userFilters.status = null
  void loadUsers(1)
}

function onUsersPageChange(next: number): void {
  void loadUsers(next)
}

function onUsersPageSizeChange(size: number): void {
  usersPageSize.value = size
  void loadUsers(1)
}

function openCreateUser(): void {
  editingUserId.value = null
  userForm.username = ''
  userForm.display_name = ''
  userForm.password = ''
  userForm.role = 'Viewer'
  userForm.status = 'active'
  userModalError.value = null
  userModalOpen.value = true
}

function openEditUser(user: UserView): void {
  editingUserId.value = user.id
  userForm.username = user.username
  userForm.display_name = user.display_name
  userForm.password = ''
  userForm.role = (roleLabelList.includes(user.roles[0] ?? '') ? user.roles[0] : 'Viewer') as RoleName
  userForm.status = user.status
  userModalError.value = null
  userModalOpen.value = true
}

async function submitUser(): Promise<void> {
  userModalError.value = null
  const username = userForm.username.trim()
  if (!editingUserId.value) {
    if (!/^[a-z0-9._-]{3,64}$/.test(username)) {
      message.warning('用户名须为 3–64 位小写字母、数字、点、下划线或连字符')
      return
    }
  }
  if (!userForm.display_name.trim()) {
    message.warning('请填写显示名称')
    return
  }
  if (!editingUserId.value || userForm.password) {
    if (userForm.password.length < 12) {
      message.warning('密码至少需要 12 位')
      return
    }
    if (userForm.password.toLowerCase() === username.toLowerCase()) {
      message.warning('密码不能与用户名相同')
      return
    }
  }
  userSubmitting.value = true
  try {
    if (editingUserId.value) {
      await systemApi.updateUser(editingUserId.value, {
        display_name: userForm.display_name.trim(),
        role: userForm.role,
        status: userForm.status,
        ...(userForm.password ? { password: userForm.password } : {}),
      })
      message.success('用户已更新')
      if (editingUserId.value === auth.user?.id) {
        await auth.refreshMe().catch(() => undefined)
      }
    } else {
      await systemApi.createUser({
        username,
        display_name: userForm.display_name.trim(),
        password: userForm.password,
        role: userForm.role,
      })
      message.success('用户已创建')
    }
    userModalOpen.value = false
    await loadUsers(editingUserId.value ? usersPage.value : 1)
  } catch (err) {
    userModalError.value = err
  } finally {
    userSubmitting.value = false
  }
}

// ------------------------------------------------------------------ audit logs
const auditLogs = ref<AuditLogView[]>([])
const auditTotal = ref(0)
const auditPage = ref(1)
const auditPageSize = ref(20)
const auditLoading = ref(false)
const auditError = ref<unknown>(null)
const auditLoaded = ref(false)
const auditFilters = reactive({
  action: '',
  actor_id: '',
  target_type: '',
  target_id: '',
  result: null as string | null,
  dateRange: null as [number, number] | null,
})

const auditResultOptions = [
  { label: '成功', value: 'success' },
  { label: '失败', value: 'failure' },
]

async function loadAuditLogs(nextPage = auditPage.value): Promise<void> {
  auditLoading.value = true
  auditError.value = null
  try {
    const range = auditFilters.dateRange
    const result = await systemApi.listAuditLogs({
      page: nextPage,
      page_size: auditPageSize.value,
      action: auditFilters.action.trim() || undefined,
      actor_id: auditFilters.actor_id.trim() || undefined,
      target_type: auditFilters.target_type.trim() || undefined,
      target_id: auditFilters.target_id.trim() || undefined,
      result: auditFilters.result ?? undefined,
      date_from: range ? new Date(range[0]).toISOString() : undefined,
      date_to: range ? new Date(range[1]).toISOString() : undefined,
      sort: '-occurred_at',
    })
    auditLogs.value = result.items
    auditTotal.value = result.total
    auditPage.value = result.page
    auditLoaded.value = true
  } catch (err) {
    auditError.value = err
  } finally {
    auditLoading.value = false
  }
}

function searchAudit(): void {
  void loadAuditLogs(1)
}

function resetAuditFilters(): void {
  auditFilters.action = ''
  auditFilters.actor_id = ''
  auditFilters.target_type = ''
  auditFilters.target_id = ''
  auditFilters.result = null
  auditFilters.dateRange = null
  void loadAuditLogs(1)
}

function onAuditPageChange(next: number): void {
  void loadAuditLogs(next)
}

function onAuditPageSizeChange(size: number): void {
  auditPageSize.value = size
  void loadAuditLogs(1)
}

function pretty(value: unknown): string {
  if (value === null || value === undefined) return '—'
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function shortId(value: string | null): string {
  if (!value) return '—'
  return value.length > 10 ? `${value.slice(0, 8)}…` : value
}

watch(activeTab, (tab) => {
  if (tab === 'users' && !usersLoaded.value) void loadUsers(1)
  if (tab === 'audit' && !auditLoaded.value) void loadAuditLogs(1)
})

onMounted(() => {
  void meta.ensureLoaded()
  void loadStatus()
})
</script>

<template>
  <div>
    <PageHeader
      title="系统管理"
      subtitle="查看系统状态与配置摘要、维护时区与 OIDC 组角色映射、管理本地用户、审计日志、外部物料 API 与 API 令牌。"
    >
      <template #extra>
        <NButton :loading="statusLoading" @click="loadStatus">刷新状态</NButton>
      </template>
    </PageHeader>

    <div class="ps-card">
      <NTabs v-model:value="activeTab" type="line">
        <NTabPane name="status" tab="系统状态">
          <ErrorAlert :error="statusError" title="系统状态加载失败" />
          <div v-if="statusLoading && !status" class="ps-empty">加载中…</div>
          <template v-if="status">
            <div class="ps-grid-cards" style="margin-top: 8px">
              <div class="ps-stat">
                <div class="ps-stat-label">应用版本</div>
                <div class="ps-stat-value" style="font-size: 20px">{{ status.version }}</div>
              </div>
              <div class="ps-stat">
                <div class="ps-stat-label">数据库类型</div>
                <div class="ps-stat-value" style="font-size: 20px">{{ status.database_type }}</div>
              </div>
              <div class="ps-stat">
                <div class="ps-stat-label">数据库结构版本（Alembic）</div>
                <div class="ps-stat-value" style="font-size: 20px">
                  {{ status.schema_revision ?? '未知' }}
                </div>
              </div>
              <div class="ps-stat">
                <div class="ps-stat-label">健康状态</div>
                <div class="ps-stat-value" style="font-size: 20px">
                  <StatusTag
                    kind="auditResult"
                    :value="status.health.status === 'ok' ? 'success' : 'failure'"
                    size="medium"
                  />
                </div>
              </div>
            </div>

            <div class="ps-two-col" style="margin-top: 16px; align-items: start">
              <div>
                <div class="ps-section-title"><span>健康检查项</span></div>
                <dl class="ps-kv">
                  <template v-for="(value, key) in status.health.checks ?? {}" :key="key">
                    <dt>{{ key }}</dt>
                    <dd>
                      <StatusTag
                        kind="auditResult"
                        :value="value === 'ok' ? 'success' : 'failure'"
                      />
                      <span class="ps-muted"> {{ value }}</span>
                    </dd>
                  </template>
                </dl>
                <div v-if="!Object.keys(status.health.checks ?? {}).length" class="ps-muted">
                  无检查项
                </div>
              </div>
              <div>
                <div class="ps-section-title"><span>当前可变设置</span></div>
                <dl class="ps-kv">
                  <dt>时区</dt>
                  <dd>{{ status.settings.timezone ?? '—' }}</dd>
                  <dt>OIDC 组角色映射</dt>
                  <dd>
                    <template v-if="Object.keys(status.settings.oidc_group_role_mappings ?? {}).length">
                      <div
                        v-for="(role, group) in status.settings.oidc_group_role_mappings"
                        :key="group"
                      >
                        <span class="ps-mono">{{ group }}</span> → {{ roleLabel(role) }}（{{ role }}）
                      </div>
                    </template>
                    <span v-else class="ps-muted">未配置</span>
                  </dd>
                </dl>
              </div>
            </div>

            <div class="ps-section-title" style="margin-top: 16px"><span>运行配置摘要（部署环境变量，只读）</span></div>
            <dl class="ps-kv">
              <dt>基础地址</dt>
              <dd>{{ status.config.base_url }}</dd>
              <dt>OIDC</dt>
              <dd>
                {{ status.config.oidc_enabled ? '已启用' : '未启用' }}
                <span v-if="status.config.oidc_issuer_url" class="ps-muted">
                  · {{ status.config.oidc_issuer_url }}
                </span>
              </dd>
              <dt>OIDC 组声明</dt>
              <dd class="ps-mono">{{ status.config.oidc_group_claim }}</dd>
              <dt>上传大小上限</dt>
              <dd>{{ formatFileSize(status.config.upload_max_size) }}（{{ status.config.upload_max_size }} 字节）</dd>
              <dt>允许的上传扩展名</dt>
              <dd class="ps-wrap">{{ status.config.allowed_extensions.join(' ') }}</dd>
              <dt>单次导入最大行数</dt>
              <dd>{{ status.config.import_max_rows }}</dd>
              <dt>会话有效期（小时）</dt>
              <dd>{{ status.config.session_ttl_hours }}</dd>
            </dl>
            <div class="ps-muted" style="margin-top: 10px">
              数据来自当前的系统设置与部署配置；修改时区与 OIDC 映射请到“系统设置”页。
            </div>
          </template>
        </NTabPane>

        <NTabPane name="settings" tab="系统设置">
          <div class="ps-stack" style="gap: 14px">
            <ErrorAlert :error="settingsError" title="保存系统设置失败" />
            <div class="ps-form-grid">
              <div class="ps-field">
                <label class="ps-field-label">系统时区（IANA 名称）</label>
                <NAutoComplete
                  v-model:value="settingsForm.timezone"
                  :options="timezoneOptions"
                  placeholder="例如 Asia/Shanghai"
                />
                <span class="ps-muted">用于界面时间显示与业务日期解释，需为合法的 IANA 时区。</span>
              </div>
            </div>

            <div>
              <div class="ps-section-title">
                <span>OIDC 组 → 角色映射</span>
                <NButton size="small" @click="addMapping">添加映射</NButton>
              </div>
              <div v-if="!settingsForm.mappings.length" class="ps-muted">
                还没有组映射。是否允许无映射用户登录及其默认角色由后端 OIDC 策略决定。
              </div>
              <div
                v-for="(row, index) in settingsForm.mappings"
                :key="index"
                class="ps-row"
                style="margin-bottom: 8px; flex-wrap: nowrap"
              >
                <NInput
                  v-model:value="row.group"
                  placeholder="OIDC 组名（大小写敏感）"
                  style="flex: 1; min-width: 160px"
                />
                <NSelect
                  v-model:value="row.role"
                  :options="roleOptions"
                  style="width: 190px; flex: none"
                />
                <NButton size="small" quaternary type="error" @click="removeMapping(index)">
                  移除
                </NButton>
              </div>
              <div class="ps-muted">
                OIDC 是否启用、发行者、客户端凭据等由部署环境变量配置；此处只修改数据库中保存的时区与组角色映射。
              </div>
            </div>

            <div class="ps-actions">
              <NButton type="primary" :loading="savingSettings" @click="saveSettings">
                保存设置
              </NButton>
              <NButton :disabled="!status" @click="status && resetSettingsForm(status)">
                恢复为已保存值
              </NButton>
            </div>
          </div>
        </NTabPane>

        <NTabPane name="users" tab="用户管理">
          <div class="ps-row" style="margin-bottom: 10px">
            <div style="width: 220px">
              <NInput
                v-model:value="userFilters.q"
                placeholder="搜索用户名或显示名称"
                clearable
                @keyup.enter="searchUsers"
              />
            </div>
            <div style="width: 140px">
              <NSelect
                v-model:value="userFilters.status"
                :options="userStatusOptions"
                placeholder="全部状态"
                clearable
              />
            </div>
            <NButton type="primary" :loading="usersLoading" @click="searchUsers">查询</NButton>
            <NButton @click="resetUserFilters">重置</NButton>
            <div class="ps-toolbar-spacer" />
            <NButton type="primary" @click="openCreateUser">新建本地用户</NButton>
          </div>
          <ErrorAlert :error="usersError" title="用户列表加载失败" />
          <div class="ps-table-wrap" style="margin-top: 8px">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>用户名</th>
                  <th>显示名称</th>
                  <th>角色</th>
                  <th>状态</th>
                  <th>登录方式</th>
                  <th>最近登录</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="user in users" :key="user.id">
                  <td class="ps-mono">
                    {{ user.username }}
                    <span v-if="user.id === auth.user?.id" class="ps-muted">（当前账号）</span>
                  </td>
                  <td>{{ user.display_name }}</td>
                  <td>
                    <span v-for="role in user.roles" :key="role" class="ps-tag-list" style="display: inline-flex; margin-right: 4px">
                      {{ roleLabel(role) }}（{{ role }}）
                    </span>
                  </td>
                  <td><StatusTag kind="active" :value="user.status" /></td>
                  <td>
                    <span class="ps-tag-list">
                      <span v-if="user.has_password" class="ps-hint-box">本地密码</span>
                      <span v-if="user.is_oidc" class="ps-hint-box">OIDC</span>
                      <span v-if="!user.has_password && !user.is_oidc" class="ps-muted">—</span>
                    </span>
                  </td>
                  <td class="ps-nowrap ps-muted">{{ formatDateTime(user.last_login_at) }}</td>
                  <td class="ps-nowrap">
                    <button type="button" class="ps-link" @click="openEditUser(user)">编辑</button>
                  </td>
                </tr>
                <tr v-if="!users.length">
                  <td colspan="7">
                    <div class="ps-empty">{{ usersLoading ? '加载中…' : '暂无用户' }}</div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="ps-pagination">
            <NPagination
              :page="usersPage"
              :page-size="usersPageSize"
              :item-count="usersTotal"
              :page-sizes="[10, 20, 50]"
              show-size-picker
              @update:page="onUsersPageChange"
              @update:page-size="onUsersPageSizeChange"
            />
          </div>
          <div class="ps-muted" style="margin-top: 8px">
            密码至少 12 位且不能与用户名相同。编辑用户时可重置本地密码；OIDC 用户的密码仅在启用本地密码后有效。
          </div>
        </NTabPane>

        <NTabPane name="audit" tab="审计日志">
          <div class="ps-filters">
            <div class="ps-field">
              <span class="ps-field-label">动作（如 part.create）</span>
              <NInput v-model:value="auditFilters.action" clearable placeholder="精确匹配动作" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">操作者 ID</span>
              <NInput v-model:value="auditFilters.actor_id" clearable placeholder="用户 ID" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">对象类型</span>
              <NInput v-model:value="auditFilters.target_type" clearable placeholder="如 part、stock_item" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">对象 ID</span>
              <NInput v-model:value="auditFilters.target_id" clearable placeholder="对象 ID" />
            </div>
            <div class="ps-field">
              <span class="ps-field-label">结果</span>
              <NSelect
                v-model:value="auditFilters.result"
                :options="auditResultOptions"
                placeholder="全部"
                clearable
              />
            </div>
            <div class="ps-field" style="grid-column: span 2">
              <span class="ps-field-label">发生时间范围</span>
              <NDatePicker
                v-model:value="auditFilters.dateRange"
                type="datetimerange"
                clearable
                style="width: 100%"
              />
            </div>
          </div>
          <div class="ps-row" style="margin-top: 12px">
            <NButton type="primary" :loading="auditLoading" @click="searchAudit">查询</NButton>
            <NButton @click="resetAuditFilters">重置</NButton>
          </div>
          <div style="margin-top: 10px">
            <ErrorAlert :error="auditError" title="审计日志加载失败" />
          </div>
          <div class="ps-table-wrap" style="margin-top: 8px">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>发生时间</th>
                  <th>动作</th>
                  <th>操作者</th>
                  <th>对象</th>
                  <th>结果</th>
                  <th>摘要</th>
                  <th>请求编号</th>
                  <th>来源 IP</th>
                  <th>详情</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="log in auditLogs" :key="log.id">
                  <td class="ps-nowrap">{{ formatDateTime(log.occurred_at) }}</td>
                  <td class="ps-mono">{{ log.action }}</td>
                  <td class="ps-mono" :title="log.actor_id ?? '系统'">{{ shortId(log.actor_id) }}</td>
                  <td>
                    <div>{{ log.target_type }}</div>
                    <div class="ps-muted ps-mono" :title="log.target_id ?? ''">{{ shortId(log.target_id) }}</div>
                  </td>
                  <td><StatusTag kind="auditResult" :value="log.result" /></td>
                  <td class="ps-wrap">{{ log.summary || '—' }}</td>
                  <td class="ps-mono" :title="log.request_id ?? ''">{{ shortId(log.request_id) }}</td>
                  <td class="ps-mono">{{ log.ip_address ?? '—' }}</td>
                  <td>
                    <details v-if="log.details !== null && log.details !== undefined">
                      <summary class="ps-link">查看</summary>
                      <pre class="ps-pre" style="margin-top: 6px; min-width: 260px">{{ pretty(log.details) }}</pre>
                    </details>
                    <span v-else class="ps-muted">—</span>
                  </td>
                </tr>
                <tr v-if="!auditLogs.length">
                  <td colspan="9">
                    <div class="ps-empty">{{ auditLoading ? '加载中…' : '没有符合条件的审计日志' }}</div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="ps-pagination">
            <NPagination
              :page="auditPage"
              :page-size="auditPageSize"
              :item-count="auditTotal"
              :page-sizes="[10, 20, 50]"
              show-size-picker
              @update:page="onAuditPageChange"
              @update:page-size="onAuditPageSizeChange"
            />
          </div>
        </NTabPane>

        <NTabPane name="external" tab="外部 API">
          <ExternalProviderSettings />
        </NTabPane>

        <NTabPane name="ai" tab="AI 配置">
          <AiSettingsPanel />
        </NTabPane>

        <NTabPane name="mcp" tab="MCP 服务">
          <McpSettingsPanel />
        </NTabPane>

        <NTabPane name="webhooks" tab="Webhook">
          <WebhookSettingsPanel />
        </NTabPane>

        <NTabPane name="tokens" tab="API 令牌">
          <ApiTokensPanel admin-mode />
        </NTabPane>
      </NTabs>
    </div>

    <NModal
      v-model:show="userModalOpen"
      preset="card"
      :title="editingUserId ? '编辑用户' : '新建本地用户'"
      :style="{ width: 'min(520px, calc(100vw - 24px))' }"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="userModalError" title="保存用户失败" />
        <div class="ps-field">
          <label class="ps-field-label">用户名（3–64 位小写字母、数字、点、下划线或连字符）</label>
          <NInput
            v-model:value="userForm.username"
            :disabled="Boolean(editingUserId)"
            placeholder="例如 zhangsan"
            autocomplete="off"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">显示名称</label>
          <NInput v-model:value="userForm.display_name" placeholder="显示名称" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">
            {{ editingUserId ? '重置密码（留空表示不修改，至少 12 位）' : '初始密码（至少 12 位）' }}
          </label>
          <NInput
            v-model:value="userForm.password"
            type="password"
            show-password-on="click"
            placeholder="至少 12 位，且不能与用户名相同"
            autocomplete="new-password"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">角色</label>
          <NSelect v-model:value="userForm.role" :options="roleOptions" />
          <span v-if="editingUserId" class="ps-muted">
            保存后该用户只保留所选角色；多角色用户请谨慎修改。
          </span>
        </div>
        <div v-if="editingUserId" class="ps-field">
          <label class="ps-field-label">状态</label>
          <NSelect v-model:value="userForm.status" :options="userStatusOptions" />
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton @click="userModalOpen = false">取消</NButton>
          <NButton type="primary" :loading="userSubmitting" @click="submitUser">保存</NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
