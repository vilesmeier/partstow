<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NSelect } from 'naive-ui'

import { partsApi } from '@/api/endpoints'
import type { PartRead } from '@/api/types'

const props = withDefaults(
  defineProps<{
    modelValue?: string | null
    placeholder?: string
    clearable?: boolean
    disabled?: boolean
    /** Backend status filter, e.g. "active" for write forms. Omit to include all non-archived. */
    status?: string
    excludeId?: string
  }>(),
  {
    modelValue: null,
    placeholder: '搜索物料编号或名称',
    clearable: true,
    disabled: false,
    status: undefined,
    excludeId: undefined,
  },
)

const emit = defineEmits<{ (event: 'update:modelValue', value: string | null): void }>()

const parts = ref<PartRead[]>([])
const loading = ref(false)
const loadError = ref(false)
let searchTimer: ReturnType<typeof setTimeout> | undefined
let sequence = 0

const options = computed(() =>
  parts.value.map((part) => ({
    label: `${part.internal_code} · ${part.name}`,
    value: part.id,
    disabled: props.excludeId === part.id,
  })),
)

async function load(query: string): Promise<void> {
  const current = ++sequence
  loading.value = true
  loadError.value = false
  try {
    const page = await partsApi.list({
      q: query.trim() || undefined,
      status: props.status,
      page: 1,
      page_size: 20,
      sort: 'internal_code',
    })
    if (current === sequence) parts.value = page.items
  } catch {
    if (current === sequence) {
      parts.value = []
      loadError.value = true
    }
  } finally {
    if (current === sequence) loading.value = false
  }
}

function onSearch(query: string): void {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => void load(query), 250)
}

function onUpdate(value: unknown): void {
  emit('update:modelValue', typeof value === 'string' ? value : null)
}

onMounted(() => void load(''))

defineExpose({ reload: () => load('') })
</script>

<template>
  <div style="width: 100%">
    <NSelect
      :value="props.modelValue ?? null"
      :options="options"
      :loading="loading"
      :placeholder="placeholder"
      :disabled="disabled"
      :clearable="clearable"
      filterable
      remote
      style="width: 100%"
      @update:value="onUpdate"
      @search="onSearch"
    />
    <div v-if="loadError" class="ps-muted" style="color: var(--ps-danger); margin-top: 2px">
      物料选项加载失败，请稍后重试
    </div>
  </div>
</template>
