<script setup lang="ts">
import { ref, watch } from 'vue'
import { NButton } from 'naive-ui'

import { bomVersionsApi } from '@/api/endpoints'
import type { BomVersionValidationView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{ versionId: string; revision?: number | null }>()

const validation = ref<BomVersionValidationView | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    validation.value = await bomVersionsApi.validation(props.versionId)
  } catch (err) {
    error.value = err
    validation.value = null
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.versionId, props.revision],
  () => {
    void load()
  },
  { immediate: true },
)
</script>

<template>
  <div class="ps-card" style="margin-top: 0">
    <div class="ps-section-title">
      <span>发布前校验</span>
      <div class="ps-row">
        <template v-if="validation">
          <StatusTag
            kind="custom"
            :value="validation.ok ? '可发布' : '存在错误'"
          />
          <span class="ps-muted">{{ formatDateTime(validation.checked_at) }}</span>
        </template>
        <NButton size="small" :loading="loading" @click="load">重新校验</NButton>
      </div>
    </div>
    <ErrorAlert :error="error" title="BOM 校验失败" />
    <div v-if="loading && !validation" class="ps-empty">正在校验…</div>
    <template v-if="validation">
      <div v-if="!validation.errors.length && !validation.warnings.length" class="ps-hint-box">
        校验通过：未发现会阻止发布的结构错误或数量/单位告警。
      </div>
      <div v-if="validation.errors.length" class="ps-stack" style="gap: 6px">
        <div class="ps-strong" style="color: var(--ps-danger)">错误（{{ validation.errors.length }}）</div>
        <div v-for="issue in validation.errors" :key="`${issue.code}-${issue.bom_item_id}`" class="ps-hint-box">
          <span class="ps-mono">{{ issue.designators || issue.bom_item_id || '—' }}</span>
          · {{ issue.message }}
          <span class="ps-muted">（{{ issue.code }}）</span>
        </div>
      </div>
      <div v-if="validation.warnings.length" class="ps-stack" style="gap: 6px; margin-top: 10px">
        <div class="ps-strong" style="color: var(--ps-warning)">
          告警（{{ validation.warnings.length }}）
        </div>
        <div v-for="issue in validation.warnings" :key="`${issue.code}-${issue.bom_item_id}`" class="ps-hint-box">
          <span class="ps-mono">{{ issue.designators || issue.bom_item_id || '—' }}</span>
          · {{ issue.message }}
          <span class="ps-muted">（{{ issue.code }}）</span>
        </div>
      </div>
    </template>
  </div>
</template>
