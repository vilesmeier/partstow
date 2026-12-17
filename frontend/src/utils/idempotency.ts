/**
 * Idempotency-Key helpers.
 *
 * Every inventory write carries a key. The same form submission (identical
 * payload) reuses its key on retry so the server can de-duplicate; changing the
 * payload (e.g. after reloading a conflicting stock revision) rotates the key.
 */

export function createIdempotencyKey(): string {
  const cryptoApi = globalThis.crypto
  if (cryptoApi && typeof cryptoApi.randomUUID === 'function') {
    return cryptoApi.randomUUID()
  }
  const random = () => Math.random().toString(16).slice(2, 10).padEnd(8, '0')
  return `${Date.now().toString(16)}-${random()}-${random()}-${random()}`
}

export class IdempotentRequest {
  private key: string | null = null
  private fingerprint: string | null = null

  /** Returns the key for this payload; rotates when the payload changes. */
  keyFor(payload: unknown): string {
    const next = JSON.stringify(payload)
    if (this.key === null || this.fingerprint !== next) {
      this.key = createIdempotencyKey()
      this.fingerprint = next
    }
    return this.key
  }

  /** Current key without changing the fingerprint (null before first use). */
  get currentKey(): string | null {
    return this.key
  }

  reset(): void {
    this.key = null
    this.fingerprint = null
  }
}
