<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { NTag, NTabs, NTabPane } from 'naive-ui'

import { partsApi } from '@/api/endpoints'
import type { TagView } from '@/api/types'
import DirectoryPanel from '@/components/DirectoryPanel.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'

const activeTab = ref<'manufacturers' | 'suppliers' | 'tags'>('manufacturers')

const tags = ref<TagView[]>([])
const tagsLoading = ref(false)
const tagsLoaded = ref(false)
const tagsError = ref<unknown>(null)

async function loadTags(): Promise<void> {
  if (tagsLoaded.value) return
  tagsLoading.value = true
  tagsError.value = null
  try {
    tags.value = await partsApi.tags()
    tagsLoaded.value = true
  } catch (err) {
    tagsError.value = err
  } finally {
    tagsLoading.value = false
  }
}

watch(activeTab, (tab) => {
  if (tab === 'tags') void loadTags()
})

onMounted(() => {
  if (activeTab.value === 'tags') void loadTags()
})
</script>

<template>
  <div>
    <PageHeader
      title="制造商与供应商"
      subtitle="分别维护制造商与供应商档案；停用后保留历史引用，但不再用于新建关系。标签由物料档案维护，此处只读。"
    />

    <div class="ps-card">
      <NTabs v-model:value="activeTab" type="line">
        <NTabPane name="manufacturers" tab="制造商">
          <DirectoryPanel key="manufacturers" kind="manufacturers" />
        </NTabPane>
        <NTabPane name="suppliers" tab="供应商">
          <DirectoryPanel key="suppliers" kind="suppliers" />
        </NTabPane>
        <NTabPane name="tags" tab="标签（只读）">
          <ErrorAlert :error="tagsError" title="标签加载失败" />
          <div v-if="tagsLoading" class="ps-empty">加载中…</div>
          <div v-else-if="!tags.length" class="ps-empty">暂无标签</div>
          <div v-else class="ps-tag-list">
            <NTag v-for="tag in tags" :key="tag.id" size="medium" :bordered="false">
              {{ tag.name }}
            </NTag>
          </div>
          <div class="ps-muted" style="margin-top: 12px">
            标签在物料新建/编辑页维护；这里仅列出当前使用的标签。
          </div>
        </NTabPane>
      </NTabs>
    </div>
  </div>
</template>
