/**
 * Same-origin API client.
 *
 * - Sends the HTTP-only session cookie with `credentials: "same-origin"`.
 * - Adds `X-CSRF-Token` to every unsafe request. The token is supplied by the
 *   Pinia auth store after login or `/auth/me`.
 * - Normalizes `{code, message, details, request_id}` errors into ApiError.
 */

export const API_PREFIX = '/api/v1'

export type HttpMethod = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
export type QueryValue = string | number | boolean | null | undefined
export const UNSAFE_METHODS: ReadonlySet<string> = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

let csrfToken: string | null = null
let unauthorizedHandler: (() => void) | null = null

export function setCsrfToken(token: string | null): void {
  csrfToken = token
}

export function getCsrfToken(): string | null {
  return csrfToken
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

export interface RequestOptions {
  method?: HttpMethod
  query?: Record<string, QueryValue>
  json?: unknown
  form?: FormData
  headers?: Record<string, string>
  idempotencyKey?: string
  signal?: AbortSignal
  /** Do not invoke the global 401 handler (used by the login request itself). */
  skipUnauthorizedHandler?: boolean
}

export interface ApiErrorInit {
  status: number
  code: string
  message: string
  details?: unknown
  requestId?: string | null
  headers?: Headers
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown
  readonly requestId: string | null
  readonly headers: Headers | undefined

  constructor(init: ApiErrorInit) {
    super(init.message)
    this.name = 'ApiError'
    this.status = init.status
    this.code = init.code
    this.details = init.details ?? null
    this.requestId = init.requestId ?? null
    this.headers = init.headers
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

export function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const base = path.startsWith('/api/') ? path : `${API_PREFIX}${path}`
  if (!query) return base
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null) continue
    if (typeof value === 'string' && value.trim() === '') continue
    params.append(key, String(value))
  }
  const search = params.toString()
  return search ? `${base}?${search}` : base
}

function isJsonResponse(response: Response): boolean {
  const contentType = response.headers.get('content-type') ?? ''
  return contentType.includes('application/json') || contentType.includes('+json')
}

async function parseError(response: Response): Promise<ApiError> {
  let body: unknown = null
  try {
    if (isJsonResponse(response) || response.status === 401 || response.status === 403) {
      body = await response.json()
    }
  } catch {
    body = null
  }
  const record = (body && typeof body === 'object' ? body : {}) as Record<string, unknown>
  const code = typeof record.code === 'string' ? record.code : `http_${response.status}`
  const message =
    typeof record.message === 'string' && record.message
      ? record.message
      : `请求失败（HTTP ${response.status}）`
  const requestId =
    typeof record.request_id === 'string' && record.request_id
      ? record.request_id
      : response.headers.get('x-request-id')
  return new ApiError({
    status: response.status,
    code,
    message,
    details: record.details ?? null,
    requestId,
    headers: response.headers,
  })
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const headers = new Headers(options.headers)
  const unsafe = UNSAFE_METHODS.has(method)
  if (unsafe) {
    const token = csrfToken
    if (token) headers.set('X-CSRF-Token', token)
  }
  if (options.idempotencyKey) {
    headers.set('Idempotency-Key', options.idempotencyKey)
  }

  let body: BodyInit | undefined
  if (options.form !== undefined) {
    body = options.form
  } else if (options.json !== undefined) {
    headers.set('Content-Type', 'application/json')
    body = JSON.stringify(options.json)
  }

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method,
      headers,
      body,
      credentials: 'same-origin',
      signal: options.signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError({
      status: 0,
      code: 'network_error',
      message: '无法连接到服务器，请检查网络连接或稍后重试',
    })
  }

  if (response.status === 401 && !options.skipUnauthorizedHandler) {
    const authError = await parseError(response)
    unauthorizedHandler?.()
    throw authError
  }

  if (!response.ok) {
    throw await parseError(response)
  }

  if (response.status === 204 || response.status === 205) {
    return undefined as T
  }

  const contentType = response.headers.get('content-type') ?? ''
  if (contentType.includes('application/json') || contentType.includes('+json')) {
    return (await response.json()) as T
  }
  if (contentType.startsWith('text/')) {
    return (await response.text()) as unknown as T
  }
  return undefined as T
}

export const api = {
  get<T>(path: string, options: Omit<RequestOptions, 'method' | 'json' | 'form'> = {}): Promise<T> {
    return request<T>(path, { ...options, method: 'GET' })
  },
  post<T>(path: string, json?: unknown, options: RequestOptions = {}): Promise<T> {
    return request<T>(path, { ...options, method: 'POST', json })
  },
  patch<T>(path: string, json?: unknown, options: RequestOptions = {}): Promise<T> {
    return request<T>(path, { ...options, method: 'PATCH', json })
  },
  delete<T>(path: string, options: RequestOptions = {}): Promise<T> {
    return request<T>(path, { ...options, method: 'DELETE' })
  },
}

/** Test helper: reset module-level CSRF and unauthorized state. */
export function __resetClientForTests(): void {
  csrfToken = null
  unauthorizedHandler = null
}
