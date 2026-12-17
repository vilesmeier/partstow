<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NTreeSelect } from 'naive-ui'

import { categoriesApi } from '@/api/endpoints'
import type { CategoryView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { buildTree } from '@/utils/tree'

const props = withDefaults(
  defineProps<{
    modelValue?: string | null
    placeholder?: string
    clearable?: boolean
    disabled?: boolean
    excludedIds?: string[]
  }>(),
  {
    modelValue: null,
    placeholder: '选择分类',
    clearable: true,
    disabled: false,
    excludedIds: () => [],
  },
)

const emit = defineEmits<{ (event: 'update:modelValue', value: string | null): void }>()

const categories = ref<CategoryView[]>([])
const loading = ref(false)
const error = ref<unknown>(null)

const options = computed(() => buildTree(categories.value, { excludedIds: props.excludedIds }))

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    categories.value = await categoriesApi.list()
  } catch (err) {
    error.value = err
  } finally {
    loading.value = false
  }
}

function onUpdate(value: unknown): void {
  emit('update:modelValue', typeof value === 'string' ? value : null)
}

onMounted(load)

defineExpose({ reload: load, categories, error })
</script>

<template>
  <div>
    <NTreeSelect
      :value="props.modelValue ?? null"
      :options="options"
      :loading="loading"
      :placeholder="placeholder"
      :disabled="disabled"
      :clearable="clearable"
      filterable
      default-expand-all
      style="width: 100%"
      @update:value="onUpdate"
      @update:show="(show: boolean) => show && !categories.length && load()"
    />
    <div v-if="error" style="margin-top: 6px">
      <ErrorAlert :error="error" title="分类加载失败" />
    </div>
  </div>
</template>
