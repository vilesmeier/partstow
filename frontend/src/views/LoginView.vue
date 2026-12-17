<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { NAlert, NButton, NInput, useMessage } from 'naive-ui'
import { useRoute, useRouter } from 'vue-router'

import { API_PREFIX } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'
import { useMetaStore } from '@/stores/meta'
import { apiErrorMessage } from '@/utils/errors'

const OIDC_ERROR_MESSAGES: Record<string, string> = {
  oidc_authorization_denied: '身份提供方拒绝了本次登录请求',
  oidc_authorization_failed: '未能从身份提供方获取授权码',
  oidc_discovery_failed: '无法连接身份提供方，请稍后重试或使用本地管理员登录',
  oidc_discovery_invalid: '身份提供方的发现配置不完整',
  oidc_issuer_mismatch: '身份提供方的 issuer 与系统配置不一致',
  oidc_token_exchange_failed: '与身份提供方交换登录凭据失败',
  oidc_state_invalid: '登录会话已失效，请重新发起 OIDC 登录',
  oidc_state_expired: '登录请求已过期，请重新发起 OIDC 登录',
  oidc_invalid_token: '身份提供方返回的凭据校验失败',
  oidc_nonce_invalid: '身份提供方返回的凭据校验失败',
  oidc_unmapped_user: '该 OIDC 账号未配置角色映射，请联系管理员',
  oidc_user_disabled: '该账号已被禁用，请联系管理员',
  oidc_disabled: '系统未启用 OIDC 登录',
}

const router = useRouter()
const route = useRoute()
const message = useMessage()
const auth = useAuthStore()
const meta = useMetaStore()

const form = reactive({ username: '', password: '' })
const submitting = ref(false)
const error = ref<unknown>(null)

const oidcError = computed(() => {
  const code = route.query.oidc_error
  if (typeof code !== 'string' || !code) return null
  return OIDC_ERROR_MESSAGES[code] ?? `OIDC 登录失败（${code}）`
})

function startOidc(): void {
  window.location.href = `${API_PREFIX}/auth/oidc/start`
}

async function submit(): Promise<void> {
  error.value = null
  if (!form.username.trim()) {
    message.warning('请输入用户名')
    return
  }
  if (!form.password) {
    message.warning('请输入密码')
    return
  }
  submitting.value = true
  try {
    await auth.login(form.username.trim(), form.password)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : ''
    await router.replace(redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : '/')
  } catch (err) {
    error.value = err
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void meta.ensureLoaded()
})
</script>

<template>
  <div class="ps-login-page">
    <div class="ps-login-card">
      <div class="ps-login-brand">
        <span class="ps-brand-mark">PS</span>
        <span class="ps-login-title">PartStow</span>
      </div>
      <p class="ps-login-subtitle">物料与库存管理 · 请登录后继续</p>

      <div class="ps-stack" style="gap: 12px">
        <NAlert v-if="oidcError" type="warning" :bordered="false" title="OIDC 登录未完成">
          {{ oidcError }}
        </NAlert>
        <ErrorAlert v-if="meta.error && !meta.meta" :error="meta.error" title="无法获取系统信息" />
        <ErrorAlert :error="error" title="登录失败" />

        <form class="ps-stack" style="gap: 12px" @submit.prevent="submit">
          <div class="ps-field">
            <label class="ps-field-label" for="login-username">用户名</label>
            <NInput
              :input-props="{ id: 'login-username' }"
              v-model:value="form.username"
              size="large"
              placeholder="本地账号用户名"
              autocomplete="username"
              :disabled="submitting"
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label" for="login-password">密码</label>
            <NInput
              :input-props="{ id: 'login-password' }"
              v-model:value="form.password"
              type="password"
              size="large"
              show-password-on="click"
              placeholder="密码"
              autocomplete="current-password"
              :disabled="submitting"
              @keyup.enter="submit"
            />
          </div>
          <NButton type="primary" attr-type="submit" size="large" block :loading="submitting">
            登录
          </NButton>
        </form>

        <template v-if="meta.oidcEnabled">
          <div class="ps-divider-text">或</div>
          <NButton size="large" block @click="startOidc">使用 OIDC 登录</NButton>
        </template>

        <div v-if="auth.bootstrapError && !error" class="ps-hint-box">
          {{ auth.bootstrapError }}
        </div>

        <p class="ps-muted">
          本地账号由管理员在“系统管理”中创建。若 OIDC 暂不可用，仍可使用本地管理员登录。
        </p>
        <p v-if="meta.meta" class="ps-muted">
          {{ meta.meta.app_name }} v{{ meta.version }}
        </p>
      </div>
    </div>
  </div>
</template>
