import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { ApiError } from '@/api/client'
import { authApi } from '@/api/endpoints'
import { setCsrfToken } from '@/api/client'
import type { AuthMe, LoginResult, PasswordChange, UserView } from '@/api/types'
import { apiErrorMessage } from '@/utils/errors'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<UserView | null>(null)
  const csrfToken = ref<string | null>(null)
  const authMethod = ref<string | null>(null)
  const initialized = ref(false)
  const loading = ref(false)
  const bootstrapError = ref<string | null>(null)
  let bootstrapPromise: Promise<void> | null = null

  const isAuthenticated = computed(() => user.value !== null)
  const permissions = computed(() => user.value?.permissions ?? [])

  function applySession(session: { user: UserView; csrf_token: string; auth_method: string }): void {
    user.value = session.user
    csrfToken.value = session.csrf_token
    authMethod.value = session.auth_method
    setCsrfToken(session.csrf_token)
    bootstrapError.value = null
  }

  function clearAuth(): void {
    user.value = null
    csrfToken.value = null
    authMethod.value = null
    setCsrfToken(null)
  }

  function hasPermission(permission: string): boolean {
    return user.value?.permissions.includes(permission) ?? false
  }

  async function bootstrap(force = false): Promise<void> {
    if (initialized.value && !force) return
    if (bootstrapPromise) return bootstrapPromise
    loading.value = true
    bootstrapPromise = (async () => {
      try {
        // A 401 here simply means "not signed in"; do not fire the global
        // unauthorized redirect while the router is still resolving the first
        // navigation (it would drop query strings such as ?oidc_error=...).
        const me: AuthMe = await authApi.me({ skipUnauthorizedHandler: true })
        applySession(me)
      } catch (error) {
        clearAuth()
        if (error instanceof ApiError && error.status === 401) {
          bootstrapError.value = null
        } else {
          bootstrapError.value = apiErrorMessage(error)
        }
      } finally {
        initialized.value = true
        loading.value = false
        bootstrapPromise = null
      }
    })()
    return bootstrapPromise
  }

  async function login(username: string, password: string): Promise<LoginResult> {
    const result = await authApi.login({ username, password })
    applySession(result)
    initialized.value = true
    return result
  }

  async function refreshMe(): Promise<void> {
    const me = await authApi.me()
    applySession(me)
  }

  /** Returns the IdP logout URL for OIDC sessions (or null for local sessions). */
  async function logout(): Promise<string | null> {
    try {
      const result = await authApi.logout()
      return result.logout_url ?? null
    } finally {
      clearAuth()
    }
  }

  async function changePassword(payload: PasswordChange): Promise<void> {
    await authApi.changePassword(payload)
  }

  return {
    user,
    csrfToken,
    authMethod,
    initialized,
    loading,
    bootstrapError,
    isAuthenticated,
    permissions,
    applySession,
    clearAuth,
    hasPermission,
    bootstrap,
    login,
    refreshMe,
    logout,
    changePassword,
  }
})
