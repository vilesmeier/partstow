<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  NButton,
  NInput,
  NPagination,
  NSelect,
  useDialog,
  useMessage,
} from 'naive-ui'
import { RouterLink, useRouter } from 'vue-router'

import { projectsApi } from '@/api/endpoints'
import type { ProjectOwnerOptionView, ProjectView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import ProjectFormModal from '@/components/project/ProjectFormModal.vue'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime } from '@/utils/format'

const auth = useAuthStore()
const router = useRouter()
const dialog = useDialog()
const message = useMessage()

const canWrite = computed(() => auth.hasPermission('bom.write'))

const filters = reactive({
  q: '',
  status: null as string | null,
  owner_id: null as string | null,
  sort: '-updated_at',
})

const sortOptions = [
  { label: '最近更新优先', value: '-updated_at' },
  { label: '最早更新优先', value: 'updated_at' },
  { label: '编号 A→Z', value: 'code' },
  { label: '编号 Z→A', value: '-code' },
  { label: '名称 A→Z', value: 'name' },
  { label: '名称 Z→A', value: '-name' },
  { label: '状态 A→Z', value: 'status' },
]

const statusOptions = [
  { label: '进行中', value: 'active' },
  { label: '已归档', value: 'archived' },
]

const projects = ref<ProjectView[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const error = ref<unknown>(null)

const owners = ref<ProjectOwnerOptionView[]>([])
const ownersError = ref<unknown>(null)

const modalOpen = ref(false)
const editing = ref<ProjectView | null>(null)

const ownerOptions = computed(() =>
  owners.value.map((owner) => ({
    label: `${owner.display_name}（${owner.username}）`,
    value: owner.id,
  })),
)

async function loadOwners(): Promise<void> {
  if (!canWrite.value) return
  try {
    owners.value = await projectsApi.ownerOptions()
    ownersError.value = null
  } catch (err) {
    owners.value = []
    ownersError.value = err
  }
}

async function load(nextPage = page.value): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const result = await projectsApi.list({
      page: nextPage,
      page_size: pageSize.value,
      q: filters.q.trim() || undefined,
      status: filters.status ?? undefined,
      owner_id: filters.owner_id ?? undefined,
      sort: filters.sort,
    })
    projects.value = result.items
    total.value = result.total
    page.value = result.page
    if (result.items.length === 0 && result.page > 1 && result.total > 0) {
      await load(result.pages)
    }
  } catch (err) {
    error.value = err
    projects.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function search(): void {
  void load(1)
}

function reset(): void {
  filters.q = ''
  filters.status = null
  filters.owner_id = null
  filters.sort = '-updated_at'
  void load(1)
}

function openCreate(): void {
  editing.value = null
  modalOpen.value = true
}

function openEdit(project: ProjectView): void {
  editing.value = project
  modalOpen.value = true
}

async function onProjectSaved(project: ProjectView): Promise<void> {
  if (editing.value) {
    await load()
  } else {
    await router.push({ name: 'project-detail', params: { id: project.id } })
  }
}

function toggleArchive(project: ProjectView): void {
  const archiving = project.status !== 'archived'
  dialog.warning({
    title: archiving ? '归档项目' : '恢复项目',
    content: archiving
      ? `归档项目“${project.code} ${project.name}”后，其 BOM 版本与明细将变为只读，不能继续编辑、发布或新建版本。归档可撤销。`
      : `恢复项目“${project.code} ${project.name}”后，将重新允许编辑其 BOM 与创建版本。`,
    positiveText: archiving ? '归档' : '恢复',
    negativeText: '取消',
    onPositiveClick: async () => {
      error.value = null
      try {
        if (archiving) await projectsApi.archive(project.id)
        else await projectsApi.unarchive(project.id)
        message.success(archiving ? '项目已归档' : '项目已恢复')
        await load()
      } catch (err) {
        error.value = err
      }
    },
  })
}

function onPageChange(next: number): void {
  void load(next)
}

function onPageSizeChange(size: number): void {
  pageSize.value = size
  void load(1)
}

function ownerLabel(project: ProjectView): string {
  if (!project.owner_id) return '未指定'
  return project.owner_display_name || project.owner_username || project.owner_id
}

onMounted(async () => {
  await loadOwners()
  await load(1)
})
</script>

<template>
  <div>
    <PageHeader
      title="项目"
      subtitle="按项目维护 BOM 版本，并进行缺料分析与采购。归档项目只读。"
    >
      <template #extra>
        <NButton
          v-if="canWrite"
          type="primary"
          @click="openCreate"
        >
          新建项目
        </NButton>
        <NButton size="small" :loading="loading" @click="load()">刷新</NButton>
      </template>
    </PageHeader>

    <div class="ps-card">
      <div class="ps-filters">
        <div class="ps-field" style="grid-column: span 2">
          <span class="ps-field-label">关键词（项目编号 / 名称）</span>
          <NInput
            v-model:value="filters.q"
            placeholder="输入关键词后回车查询"
            clearable
            @keyup.enter="search"
          />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">状态</span>
          <NSelect
            v-model:value="filters.status"
            :options="statusOptions"
            placeholder="全部状态"
            clearable
          />
        </div>
        <div v-if="canWrite" class="ps-field">
          <span class="ps-field-label">负责人</span>
          <NSelect
            v-model:value="filters.owner_id"
            :options="ownerOptions"
            placeholder="全部负责人"
            clearable
            filterable
          />
        </div>
        <div class="ps-field">
          <span class="ps-field-label">排序</span>
          <NSelect v-model:value="filters.sort" :options="sortOptions" />
        </div>
      </div>
      <div class="ps-actions" style="margin-top: 12px">
        <NButton type="primary" size="small" :loading="loading" @click="search">查询</NButton>
        <NButton size="small" @click="reset">重置</NButton>
        <span v-if="ownersError" class="ps-muted" style="color: var(--ps-warning)">
          负责人选项加载失败，暂时无法按负责人筛选或指定负责人
        </span>
      </div>
    </div>

    <ErrorAlert :error="error" title="项目列表加载失败" style="margin-top: 12px" />
    <div v-if="error" class="ps-actions" style="margin-top: 10px">
      <NButton size="small" @click="load(page)">重试</NButton>
    </div>

    <div class="ps-card">
      <div class="ps-section-title">
        <span>项目列表</span>
        <span class="ps-muted">共 {{ total }} 个</span>
      </div>
      <div class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr>
              <th>项目编号 / 名称</th>
              <th>状态</th>
              <th>负责人</th>
              <th class="ps-num">BOM 数</th>
              <th>更新时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="project in projects" :key="project.id">
              <td class="ps-wrap">
                <RouterLink
                  class="ps-link ps-mono"
                  :to="{ name: 'project-detail', params: { id: project.id } }"
                >
                  {{ project.code }}
                </RouterLink>
                <div>{{ project.name }}</div>
                <div v-if="project.description" class="ps-muted ps-ellipsis">
                  {{ project.description }}
                </div>
              </td>
              <td><StatusTag kind="project" :value="project.status" /></td>
              <td>{{ ownerLabel(project) }}</td>
              <td class="ps-num">{{ project.bom_count }}</td>
              <td class="ps-nowrap">{{ formatDateTime(project.updated_at) }}</td>
              <td class="ps-nowrap">
                <div class="ps-actions">
                  <RouterLink
                    class="ps-link"
                    :to="{ name: 'project-detail', params: { id: project.id } }"
                  >
                    查看
                  </RouterLink>
                  <button
                    v-if="canWrite && project.status === 'active'"
                    type="button"
                    class="ps-link"
                    @click="openEdit(project)"
                  >
                    编辑
                  </button>
                  <button
                    v-if="canWrite"
                    type="button"
                    class="ps-link"
                    @click="toggleArchive(project)"
                  >
                    {{ project.status === 'archived' ? '恢复' : '归档' }}
                  </button>
                </div>
              </td>
            </tr>
            <tr v-if="!projects.length">
              <td colspan="6">
                <div class="ps-empty">
                  {{ loading ? '加载中…' : error ? '加载失败，请重试' : '暂无项目' }}
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="ps-pagination">
        <NPagination
          :page="page"
          :page-size="pageSize"
          :item-count="total"
          :page-sizes="[10, 20, 50]"
          show-size-picker
          @update:page="onPageChange"
          @update:page-size="onPageSizeChange"
        />
      </div>
    </div>

    <ProjectFormModal v-model:show="modalOpen" :project="editing" @saved="onProjectSaved" />
  </div>
</template>
