<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NSelect } from 'naive-ui'

import { locationsApi } from '@/api/endpoints'
import type { LocationView } from '@/api/types'

const props = withDefaults(
  defineProps<{
    modelValue?: string | null
    placeholder?: string
    clearable?: boolean
    disabled?: boolean
    includeDisabled?: boolean
    excludeId?: string
    /** Restrict options to locations with this availability (e.g. receipt disposition). */
    availability?: 'normal' | 'quarantine'
  }>(),
  {
    modelValue: null,
    placeholder: '选择库位',
    clearable: true,
    disabled: false,
    includeDisabled: false,
    excludeId: undefined,
    availability: undefined,
  },
)

const emit = defineEmits<{ (event: 'update:modelValue', value: string | null): void }>()

const locations = ref<LocationView[]>([])
const loading = ref(false)
const loadError = ref(false)

const options = computed(() =>
  [...locations.value]
    .filter((location) => props.includeDisabled || location.status === 'active')
    .filter((location) => !props.availability || location.availability === props.availability)
    .sort((a, b) => a.path.join('/').localeCompare(b.path.join('/'), 'zh-CN'))
    .map((location) => ({
      label:
        `${location.path.join(' / ')}（${location.code}）` +
        (location.availability === 'quarantine' ? ' · 隔离' : '') +
        (location.status !== 'active' ? ' · 已停用' : ''),
      value: location.id,
      disabled: props.excludeId === location.id,
    })),
)

async function load(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    locations.value = await locationsApi.list()
  } catch {
    locations.value = []
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function onUpdate(value: unknown): void {
  emit('update:modelValue', typeof value === 'string' ? value : null)
}

onMounted(() => void load())

defineExpose({ reload: load })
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
      style="width: 100%"
      @update:value="onUpdate"
    />
    <div v-if="loadError" class="ps-muted" style="color: var(--ps-danger); margin-top: 2px">
      库位选项加载失败，请稍后重试
    </div>
  </div>
</template>
