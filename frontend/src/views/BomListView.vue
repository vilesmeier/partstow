<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NButton, NInput, NPagination, NSelect } from 'naive-ui'
import { RouterLink, useRouter } from 'vue-router'

import { bomsApi, projectsApi } from '@/api/endpoints'
import type { BomView, ProjectView } from '@/api/types'
import BomCopyModal from '@/components/project/BomCopyModal.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import { useAuthStore } from '@/stores/auth'
import { bomTypeLabel, formatDateTime } from '@/utils/format'

const router = useRouter()
const auth = useAuthStore()
const canWrite = computed(() => auth.hasPermission('bom.write'))
const pageSize = 20
const loading = ref(false)
const error = ref<unknown>(null)
const boms = ref<BomView[]>([])
const total = ref(0)
const page = ref(1)
const q = ref('')
const projectId = ref<string | null>(null)
const bomType = ref<string | null>(null)
const status = ref<string | null>(null)
const projects = ref<ProjectView[]>([])

const copyOpen = ref(false)
const copyTarget = ref<BomView | null>(null)

const projectOptions = computed(() =>
  projects.value.map((project) => ({
    label: `${project.code} · ${project.name}`,
    value: project.id,
  })),
)
const typeOptions = [
  { label: 'PCB', value: 'pcb' },
  { label: '单板', value: 'board' },
  { label: '模块', value: 'module' },
  { label: '整机', value: 'system' },
  { label: '通用', value: 'generic' },
]
const statusOptions = [
  { label: '启用', value: 'active' },
  { label: '已归档', value: 'archived' },
]

async function loadProjects(): Promise<void> {
  try {
    const result = await projectsApi.list({ page: 1, page_size: 100, sort: 'code' })
    projects.value = result.items
  } catch {
    projects.value = []
  }
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const result = await bomsApi.list({
      page: page.value,
      page_size: pageSize,
      q: q.value.trim() || undefined,
      project_id: projectId.value ?? undefined,
      bom_type: bomType.value ?? undefined,
      status: status.value ?? undefined,
      sort: '-updated_at',
    })
    boms.value = result.items
    total.value = result.total
  } catch (err) {
    error.value = err
    boms.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function reload(): void {
  page.value = 1
  void load()
}

function onPage(next: number): void {
  page.value = next
  void load()
}

function openCopy(bom: BomView): void {
  copyTarget.value = bom
  copyOpen.value = true
}

function onCopied(): void {
  void load()
}

function routerBack(): void {
  void router.push({ name: 'projects' })
}

watch([projectId, bomType, status], reload)
watch(q, (value) => {
  if (!value.trim()) reload()
})
onMounted(() => {
  void loadProjects()
  void load()
})
</script>

<template>
  <div>
    <PageHeader
      title="BOM 列表"
      subtitle="跨项目搜索、筛选与复制 BOM；版本与父子依赖在 BOM 详情和引用面板中继续查看"
    >
      <template #extra>
        <NButton size="small" @click="routerBack">返回项目</NButton>
      </template>
    </PageHeader>
    <div class="ps-card">
      <div class="ps-toolbar">
        <div class="ps-field" style="min-width: 240px; max-width: 360px">
          <label class="ps-field-label">搜索</label>
          <NInput
            v-model:value="q"
            placeholder="BOM 编号 / 名称 / 项目 / 描述"
            clearable
            @keyup.enter="reload"
          />
        </div>
        <div class="ps-field" style="min-width: 210px">
          <label class="ps-field-label">项目</label>
          <NSelect v-model:value="projectId" :options="projectOptions" clearable filterable placeholder="全部项目" />
        </div>
        <div class="ps-field" style="min-width: 140px">
          <label class="ps-field-label">BOM 类型</label>
          <NSelect v-model:value="bomType" :options="typeOptions" clearable placeholder="全部类型" />
        </div>
        <div class="ps-field" style="min-width: 140px">
          <label class="ps-field-label">状态</label>
          <NSelect v-model:value="status" :options="statusOptions" clearable placeholder="全部状态" />
        </div>
        <div class="ps-field" style="align-self: flex-end">
          <NButton type="primary" :loading="loading" @click="reload">查询</NButton>
        </div>
      </div>
      <ErrorAlert :error="error" title="BOM 列表加载失败" />
      <div v-if="loading && !boms.length" class="ps-empty">加载中…</div>
      <div v-else-if="boms.length" class="ps-table-wrap" style="margin-top: 10px">
        <table class="ps-table">
          <thead>
            <tr>
              <th>BOM</th>
              <th>项目</th>
              <th>类型</th>
              <th>状态</th>
              <th>当前版本</th>
              <th class="ps-num">版本数</th>
              <th class="ps-num">子 BOM 依赖</th>
              <th class="ps-num">父级引用</th>
              <th>更新时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="bom in boms" :key="bom.id">
              <td class="ps-wrap">
                <RouterLink class="ps-link ps-mono" :to="{ name: 'bom-detail', params: { id: bom.id } }">
                  {{ bom.code }}
                </RouterLink>
                <div>{{ bom.name }}</div>
                <div v-if="bom.description" class="ps-muted">{{ bom.description }}</div>
              </td>
              <td class="ps-wrap">
                <RouterLink class="ps-link" :to="{ name: 'project-detail', params: { id: bom.project_id } }">
                  {{ bom.project_code }}
                </RouterLink>
                <div class="ps-muted">{{ bom.project_name }}</div>
              </td>
              <td>{{ bomTypeLabel(bom.bom_type) }}</td>
              <td><StatusTag kind="bomStatus" :value="bom.status" /></td>
              <td>
                <RouterLink
                  v-if="bom.current_version_id"
                  class="ps-link"
                  :to="{
                    name: 'bom-detail',
                    params: { id: bom.id },
                    query: { version: bom.current_version_id },
                  }"
                >
                  {{ bom.current_version }}
                </RouterLink>
                <span v-else class="ps-muted">—</span>
              </td>
              <td class="ps-num">{{ bom.version_count }}</td>
              <td class="ps-num">{{ bom.subassembly_count }}</td>
              <td class="ps-num">{{ bom.parent_reference_count }}</td>
              <td class="ps-nowrap ps-muted">{{ formatDateTime(bom.updated_at) }}</td>
              <td class="ps-nowrap">
                <RouterLink class="ps-link" :to="{ name: 'bom-detail', params: { id: bom.id } }">
                  打开
                </RouterLink>
                <button
                  v-if="canWrite"
                  type="button"
                  class="ps-link"
                  style="margin-left: 8px"
                  @click="openCopy(bom)"
                >
                  复制
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="ps-empty">没有符合条件的 BOM</div>
      <div v-if="total > pageSize" class="ps-row" style="justify-content: flex-end; margin-top: 10px">
        <NPagination :page="page" :page-size="pageSize" :item-count="total" @update:page="onPage" />
      </div>
    </div>

    <BomCopyModal
      v-if="copyTarget"
      v-model:show="copyOpen"
      :bom="copyTarget"
      @copied="onCopied"
    />
  </div>
</template>