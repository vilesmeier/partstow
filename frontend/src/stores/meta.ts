import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { authApi } from '@/api/endpoints'
import type { PublicMeta, UnitFamily } from '@/api/types'
import { setDisplayTimezone } from '@/utils/format'

/** Public system metadata (`/api/v1/meta`), loaded once and shared by forms. */
export const useMetaStore = defineStore('meta', () => {
  const meta = ref<PublicMeta | null>(null)
  const loading = ref(false)
  const error = ref<unknown>(null)
  const loaded = ref(false)
  let pending: Promise<void> | null = null

  const version = computed(() => meta.value?.version ?? '')
  const oidcEnabled = computed(() => meta.value?.oidc_enabled ?? false)
  const unitFamilies = computed<UnitFamily[]>(() => meta.value?.unit_families ?? [])
  const inventoryUnitSuggestions = computed(() => meta.value?.inventory_unit_suggestions ?? [])
  const allowedExtensions = computed(() => meta.value?.allowed_extensions ?? [])
  const uploadMaxSize = computed(() => meta.value?.upload_max_size ?? 0)
  const importMaxRows = computed(() => meta.value?.import_max_rows ?? 0)
  const timezone = computed(() => meta.value?.timezone ?? undefined)

  async function ensureLoaded(force = false): Promise<void> {
    if (loaded.value && !force) return
    if (pending) return pending
    loading.value = true
    error.value = null
    pending = (async () => {
      try {
        const data = await authApi.meta()
        meta.value = data
        loaded.value = true
        setDisplayTimezone(data.timezone)
      } catch (err) {
        error.value = err
      } finally {
        loading.value = false
        pending = null
      }
    })()
    return pending
  }

  return {
    meta,
    loading,
    error,
    loaded,
    version,
    oidcEnabled,
    unitFamilies,
    inventoryUnitSuggestions,
    allowedExtensions,
    uploadMaxSize,
    importMaxRows,
    timezone,
    ensureLoaded,
  }
})
