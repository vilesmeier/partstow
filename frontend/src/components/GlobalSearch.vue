<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { NInput } from 'naive-ui'
import { useRouter } from 'vue-router'

import { searchApi } from '@/api/endpoints'
import type { PartRead } from '@/api/types'

const router = useRouter()
const query = ref('')
const results = ref<PartRead[]>([])
const searching = ref(false)
const panelOpen = ref(false)
let debounceTimer: ReturnType<typeof setTimeout> | undefined
let blurTimer: ReturnType<typeof setTimeout> | undefined
let sequence = 0

function onUpdate(value: string): void {
  query.value = value
  if (debounceTimer) clearTimeout(debounceTimer)
  if (!value.trim()) {
    results.value = []
    searching.value = false
    return
  }
  panelOpen.value = true
  debounceTimer = setTimeout(() => void runSearch(value), 250)
}

async function runSearch(text: string): Promise<void> {
  const current = ++sequence
  searching.value = true
  try {
    const page = await searchApi.search(text.trim(), 7)
    if (current === sequence) results.value = page.items
  } catch {
    if (current === sequence) results.value = []
  } finally {
    if (current === sequence) searching.value = false
  }
}

function onFocus(): void {
  if (blurTimer) clearTimeout(blurTimer)
  if (query.value.trim()) {
    panelOpen.value = true
    if (!results.value.length) void runSearch(query.value)
  }
}

function onBlur(): void {
  blurTimer = setTimeout(() => {
    panelOpen.value = false
  }, 150)
}

function closePanel(): void {
  panelOpen.value = false
}

function clearSearch(): void {
  query.value = ''
  results.value = []
  panelOpen.value = false
}

function openPart(part: PartRead): void {
  clearSearch()
  void router.push({ name: 'part-detail', params: { id: part.id } })
}

function submitSearch(): void {
  const text = query.value.trim()
  if (!text) return
  clearSearch()
  void router.push({ name: 'parts', query: { q: text } })
}

function onEnter(): void {
  submitSearch()
}

onBeforeUnmount(() => {
  if (debounceTimer) clearTimeout(debounceTimer)
  if (blurTimer) clearTimeout(blurTimer)
})
</script>

<template>
  <div class="ps-global-search">
    <NInput
      :value="query"
      size="small"
      clearable
      placeholder="搜索物料编号、名称、型号或标签…"
      aria-label="全局搜索物料"
      @update:value="onUpdate"
      @focus="onFocus"
      @blur="onBlur"
      @keydown.enter="onEnter"
      @keydown.esc="closePanel"
    />
    <div v-if="panelOpen && query.trim()" class="ps-search-panel">
      <div v-if="searching" class="ps-search-empty">搜索中…</div>
      <template v-else>
        <button
          v-for="part in results"
          :key="part.id"
          type="button"
          class="ps-search-item"
          @mousedown.prevent="openPart(part)"
        >
          <span>
            <strong>{{ part.internal_code }}</strong> · {{ part.name }}
          </span>
          <small>
            {{
              [part.mpn, part.manufacturer_name, part.category_path.join(' / ')]
                .filter(Boolean)
                .join(' · ') || '—'
            }}
          </small>
        </button>
        <div v-if="!results.length" class="ps-search-empty">未找到匹配的物料</div>
        <button type="button" class="ps-search-item" @mousedown.prevent="submitSearch">
          <small>查看“{{ query.trim() }}”的全部结果</small>
        </button>
      </template>
    </div>
  </div>
</template>
