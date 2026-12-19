<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NButton, NPagination } from 'naive-ui'
import { RouterLink } from 'vue-router'

import { bomsApi } from '@/api/endpoints'
import type { BomPathStepView, SubBomUsageView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { formatQuantity } from '@/utils/format'

const props = defineProps<{ bomId: string; versionId?: string | null }>()

const items = ref<SubBomUsageView[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const loading = ref(false)
const error = ref<unknown>(null)
const includeIndirect = ref(true)
const outdatedOnly = ref(false)
const onlyCurrentVersion = ref(false)

const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

function pathLabel(path: BomPathStepView[]): string {
  return path
    .map((step) => `${step.bom_code}@${step.version}[${step.designators || '—'}]`)
    .join(' → ')
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const result = await bomsApi.whereUsed(props.bomId, {
      page: page.value,
      page_size: pageSize,
      version_id: onlyCurrentVersion.value && props.versionId ? props.versionId : undefined,
      include_indirect: includeIndirect.value,
      outdated_only: outdatedOnly.value,
    })
    items.value = result.items
    total.value = result.total
  } catch (err) {
    error.value = err
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function reload(): void {
  page.value = 1
  void load()
}

watch(
  () => [props.bomId, props.versionId],
  () => {
    void load()
  },
  { immediate: true },
)
watch([includeIndirect, outdatedOnly, onlyCurrentVersion], reload)

onMounted(() => {
  void load()
})

function onPage(next: number): void {
  page.value = next
  void load()
}
</script>

<template>
  <div class="ps-card" style="margin-top: 0">
    <div class="ps-section-title">
      <span>父级引用（Where-used）</span>
      <span class="ps-muted">共 {{ total }} 条</span>
    </div>
    <div class="ps-toolbar">
      <label class="ps-row" style="gap: 6px; cursor: pointer">
        <input v-model="includeIndirect" type="checkbox" class="ps-checkbox" />
        <span>包含间接父级</span>
      </label>
      <label class="ps-row" style="gap: 6px; cursor: pointer">
        <input v-model="outdatedOnly" type="checkbox" class="ps-checkbox" />
        <span>只看引用旧版子 BOM</span>
      </label>
      <label v-if="versionId" class="ps-row" style="gap: 6px; cursor: pointer">
        <input v-model="onlyCurrentVersion" type="checkbox" class="ps-checkbox" />
        <span>仅当前查看版本</span>
      </label>
      <div class="ps-toolbar-spacer" />
      <NButton size="small" :loading="loading" @click="load">刷新</NButton>
    </div>
    <ErrorAlert :error="error" title="父级引用加载失败" />
    <div v-if="loading && !items.length" class="ps-empty">加载中…</div>
    <div v-else-if="items.length" class="ps-table-wrap">
      <table class="ps-table">
        <thead>
          <tr>
            <th>父级项目</th>
            <th>父级 BOM / 版本</th>
            <th>引用位号</th>
            <th>引用子版本</th>
            <th>高层判定</th>
            <th>路径</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="entry in items"
            :key="`${entry.bom_version_id}-${entry.bom_item_id}-${entry.referenced_version_id}-${entry.path.map((step) => step.bom_item_id).join('-')}`"
          >
            <td class="ps-wrap">
              <RouterLink
                class="ps-link ps-mono"
                :to="{ name: 'project-detail', params: { id: entry.project_id } }"
              >
                {{ entry.project_code }}
              </RouterLink>
              <div class="ps-muted">{{ entry.project_name }}</div>
            </td>
            <td class="ps-wrap">
              <RouterLink
                class="ps-link"
                :to="{
                  name: 'bom-detail',
                  params: { id: entry.bom_id },
                  query: { version: entry.bom_version_id },
                }"
              >
                {{ entry.bom_code }} · {{ entry.bom_name }} / {{ entry.version }}
              </RouterLink>
              <StatusTag kind="bomVersion" :value="entry.state" />
              <div class="ps-muted">{{ entry.bom_type }}</div>
            </td>
            <td class="ps-wrap">
              <div class="ps-mono">{{ entry.designators || '—' }}</div>
              <div class="ps-muted">
                {{ formatQuantity(entry.quantity, entry.unit) }} · {{ entry.direct ? '直接父级' : `${entry.level} 级间接父级` }}
              </div>
              <StatusTag v-if="entry.dnp" kind="custom" value="DNP" />
              <StatusTag v-if="!entry.enabled" kind="custom" value="停用" />
            </td>
            <td class="ps-wrap">
              {{ entry.referenced_version }}
              <StatusTag v-if="entry.outdated" kind="custom" value="旧版本" />
              <div v-if="entry.latest_version" class="ps-muted">
                当前版本：{{ entry.latest_version }}
              </div>
            </td>
            <td class="ps-wrap">
              <div v-if="entry.outdated" class="ps-muted">可能受子版本升级影响</div>
              <span v-else class="ps-muted">已引用当前版本</span>
            </td>
            <td class="ps-wrap ps-muted">{{ pathLabel(entry.path) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-else class="ps-empty">该 BOM 尚未被其他 BOM 引用</div>
    <div v-if="total > pageSize" class="ps-row" style="justify-content: flex-end; margin-top: 10px">
      <NPagination
        :page="page"
        :page-count="pageCount"
        :page-size="pageSize"
        @update:page="onPage"
      />
    </div>
  </div>
</template>
