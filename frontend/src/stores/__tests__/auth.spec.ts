import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import { ApiError, getCsrfToken, setCsrfToken } from '@/api/client'
import type { UserView } from '@/api/types'
import { authApi } from '@/api/endpoints'
import { useAuthStore } from '../auth'

vi.mock('@/api/endpoints', () => ({
  authApi: {
    login: vi.fn(),
    me: vi.fn(),
    logout: vi.fn(),
    changePassword: vi.fn(),
  },
}))

const mocked = vi.mocked(authApi)

const user: UserView = {
  id: 'user-1',
  username: 'alice',
  display_name: 'Alice',
  email: 'alice@example.com',
  status: 'active',
  roles: ['Editor'],
  permissions: ['inventory.write', 'material.edit'],
  has_password: true,
  is_oidc: false,
  last_login_at: null,
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

describe('auth store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    setCsrfToken(null)
    vi.clearAllMocks()
  })

  it('login stores the user, CSRF token and auth method', async () => {
    mocked.login.mockResolvedValue({
      user,
      csrf_token: 'csrf-login',
      auth_method: 'local',
      expires_at: '2026-12-19T00:00:00Z',
    })
    const store = useAuthStore()
    expect(store.isAuthenticated).toBe(false)

    await store.login('alice', 'secret-password')

    expect(mocked.login).toHaveBeenCalledWith({ username: 'alice', password: 'secret-password' })
    expect(store.user).toEqual(user)
    expect(store.csrfToken).toBe('csrf-login')
    expect(store.authMethod).toBe('local')
    expect(store.isAuthenticated).toBe(true)
    expect(store.initialized).toBe(true)
    expect(getCsrfToken()).toBe('csrf-login')
    expect(store.hasPermission('material.edit')).toBe(true)
    expect(store.hasPermission('system.admin')).toBe(false)
  })

  it('bootstrap calls /auth/me once and caches the result', async () => {
    mocked.me.mockResolvedValue({ user, csrf_token: 'csrf-me', auth_method: 'local' })
    const store = useAuthStore()

    await store.bootstrap()
    await store.bootstrap()

    expect(mocked.me).toHaveBeenCalledTimes(1)
    expect(store.user).toEqual(user)
    expect(getCsrfToken()).toBe('csrf-me')
    expect(store.initialized).toBe(true)
  })

  it('concurrent bootstrap calls share one in-flight request', async () => {
    const pending = deferred<{ user: UserView; csrf_token: string; auth_method: string }>()
    mocked.me.mockReturnValue(pending.promise)
    const store = useAuthStore()

    const first = store.bootstrap()
    const second = store.bootstrap()
    pending.resolve({ user, csrf_token: 'csrf-shared', auth_method: 'local' })
    await Promise.all([first, second])

    expect(mocked.me).toHaveBeenCalledTimes(1)
    expect(store.user).toEqual(user)
    expect(getCsrfToken()).toBe('csrf-shared')
  })

  it('bootstrap treats 401 as unauthenticated without an error banner', async () => {
    mocked.me.mockRejectedValue(
      new ApiError({ status: 401, code: 'invalid_session', message: 'Session is missing' }),
    )
    const store = useAuthStore()

    await store.bootstrap()

    expect(store.isAuthenticated).toBe(false)
    expect(store.initialized).toBe(true)
    expect(store.bootstrapError).toBeNull()
    expect(getCsrfToken()).toBeNull()
  })

  it('bootstrap reports other failures through bootstrapError', async () => {
    mocked.me.mockRejectedValue(
      new ApiError({ status: 0, code: 'network_error', message: '无法连接到服务器' }),
    )
    const store = useAuthStore()

    await store.bootstrap()

    expect(store.isAuthenticated).toBe(false)
    expect(store.initialized).toBe(true)
    expect(store.bootstrapError).toContain('无法连接到服务器')
  })

  it('logout clears local state and returns the OIDC logout URL', async () => {
    mocked.login.mockResolvedValue({
      user,
      csrf_token: 'csrf-login',
      auth_method: 'local',
      expires_at: '2026-12-19T00:00:00Z',
    })
    mocked.logout.mockResolvedValue({ logout_url: 'https://idp.example.com/logout' })
    const store = useAuthStore()
    await store.login('alice', 'secret-password')

    const logoutUrl = await store.logout()

    expect(logoutUrl).toBe('https://idp.example.com/logout')
    expect(store.user).toBeNull()
    expect(store.csrfToken).toBeNull()
    expect(getCsrfToken()).toBeNull()
    expect(store.isAuthenticated).toBe(false)
  })

  it('logout clears local state even if the API call fails', async () => {
    mocked.login.mockResolvedValue({
      user,
      csrf_token: 'csrf-login',
      auth_method: 'local',
      expires_at: '2026-12-19T00:00:00Z',
    })
    mocked.logout.mockRejectedValue(
      new ApiError({ status: 0, code: 'network_error', message: '无法连接到服务器' }),
    )
    const store = useAuthStore()
    await store.login('alice', 'secret-password')

    await expect(store.logout()).rejects.toMatchObject({ code: 'network_error' })
    expect(store.user).toBeNull()
    expect(getCsrfToken()).toBeNull()
  })

  it('changePassword forwards credentials to the API', async () => {
    mocked.changePassword.mockResolvedValue(undefined)
    const store = useAuthStore()

    await store.changePassword({ current_password: 'old-password', new_password: 'new-password-123' })

    expect(mocked.changePassword).toHaveBeenCalledWith({
      current_password: 'old-password',
      new_password: 'new-password-123',
    })
  })

  it('refreshMe updates the stored user and CSRF token', async () => {
    const updated = { ...user, display_name: 'Alice Updated', roles: ['Admin'], permissions: ['system.admin'] }
    mocked.me.mockResolvedValue({ user: updated, csrf_token: 'csrf-new', auth_method: 'oidc' })
    const store = useAuthStore()

    await store.refreshMe()

    expect(store.user?.display_name).toBe('Alice Updated')
    expect(store.csrfToken).toBe('csrf-new')
    expect(store.authMethod).toBe('oidc')
    expect(getCsrfToken()).toBe('csrf-new')
  })
})
