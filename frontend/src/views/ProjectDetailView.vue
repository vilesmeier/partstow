<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, NPagination, useDialog, useMessage } from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { inventoryApi, projectsApi } from '@/api/endpoints'
import type { BomView, MovementView, ProjectDetail, ProjectView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import BomCopyModal from '@/components/project/BomCopyModal.vue'
import ProjectFormModal from '@/components/project/ProjectFormModal.vue'
import { useAuthStore } from '@/stores/auth'
import {
  bomStatusLabel,
  bomTypeLabel,
  formatDateTime,
  formatQuantity,
} from '@/utils/format'

const route = useRoute()
const router = useRouter()
const dialog = useDialog()
const message = useMessage()
const auth = useAuthStore()

const projectId = computed(() => String(route.params.id ?? ''))
const canWrite = computed(() => auth.hasPermission('bom.write'))
const project = ref<ProjectDetail | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)
const actionError = ref<unknown>(null)

const editOpen = ref(false)
const copyOpen = ref(false)
const copyTarget = ref<BomView | null>(null)

const bomModalOpen = ref(false)
const bomError = ref<unknown>(null)
const creatingBom = ref(false)
const bomForm = reactive({ code: '', name: '' })

const movements = ref<MovementView[]>([])
const movementsTotal = ref(0)
const movementsPage = ref(1)
const movementPageSize = 10
const movementsLoading = ref(false)
const movementsError = ref<unknown>(null)

const canWriteActive = computed(
  () => canWrite.value && project.value?.status === 'active',
)

async function loadProject(): Promise<void> {
  loading.value = true
  error.value = null
  actionError.value = null
  try {
    project.value = await projectsApi.get(projectId.value)
  } catch (err) {
    error.value = err
    project.value = null
  } finally {
    loading.value = false
  }
}

async function loadMovements(nextPage = movementsPage.value): Promise<void> {
  movementsLoading.value = true
  movementsError.value = null
  try {
    const result = await inventoryApi.listMovements({
      project_id: projectId.value,
      page: nextPage,
      page_size: movementPageSize,
      sort: '-occurred_at',
    })
    movements.value = result.items
    movementsTotal.value = result.total
    movementsPage.value = result.page
  } catch (err) {
    movementsError.value = err
    movements.value = []
    movementsTotal.value = 0
  } finally {
    movementsLoading.value = false
  }
}

function onProjectSaved(saved: ProjectView): void {
  if (saved.id === projectId.value) {
    void loadProject()
  }
}

function toggleArchive(): void {
  const current = project.value
  if (!current) return
  const archiving = current.status !== 'archived'
  dialog.warning({
    title: archiving ? '归档项目' : '恢复项目',
    content: archiving
      ? '归档后项目与其 BOM 版本均为只读：不能编辑、创建版本或发布。购买申请、缺料分析与历史记录仍可查看。'
      : '恢复项目后将重新允许编辑 BOM 与创建版本。',
    positiveText: archiving ? '归档' : '恢复',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        project.value = archiving
          ? await projectsApi.archive(current.id)
          : await projectsApi.unarchive(current.id)
        message.success(archiving ? '项目已归档' : '项目已恢复')
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

function openBomModal(): void {
  bomForm.code = ''
  bomForm.name = ''
  bomError.value = null
  bomModalOpen.value = true
}

async function createBom(): Promise<void> {
  const current = project.value
  if (!current) return
  bomError.value = null
  if (!bomForm.code.trim()) {
    message.warning('请填写 BOM 编号')
    return
  }
  if (!bomForm.name.trim()) {
    message.warning('请填写 BOM 名称')
    return
  }
  creatingBom.value = true
  try {
    const bom = await projectsApi.createBom(current.id, {
      code: bomForm.code.trim(),
      name: bomForm.name.trim(),
    })
    message.success('BOM 已创建，请继续创建版本')
    bomModalOpen.value = false
    await router.push({ name: 'bom-detail', params: { id: bom.id } })
  } catch (err) {
    bomError.value = err
  } finally {
    creatingBom.value = false
  }
}

function openCopy(bom: BomView): void {
  copyTarget.value = bom
  copyOpen.value = true
}

function onBomCopied(): void {
  void loadProject()
}

function versionLink(bomId: string, versionId: string) {
  return { name: 'bom-detail', params: { id: bomId }, query: { version: versionId } }
}

function movementBomLink(movement: MovementView) {
  if (!movement.bom_id) return null
  return {
    name: 'bom-detail',
    params: { id: movement.bom_id },
    query: movement.bom_version_id ? { version: movement.bom_version_id } : {},
  }
}

function onMovementPage(next: number): void {
  void loadMovements(next)
}

watch(projectId, () => {
  void loadProject()
  void loadMovements(1)
})

onMounted(() => {
  void loadProject()
  void loadMovements(1)
})
</script>

<template>
  <div>
    <PageHeader
      :title="project ? `${project.code} · ${project.name}` : '项目详情'"
      :subtitle="project ? '项目信息、BOM 版本与项目出库记录' : '加载中…'"
    >
      <template #extra>
        <NButton size="small" @click="router.push({ name: 'projects' })">返回项目列表</NButton>
        <StatusTag v-if="project" kind="project" :value="project.status" />
        <NButton
          v-if="canWrite && project"
          size="small"
          type="primary"
          :disabled="project.status !== 'active'"
          @click="editOpen = true"
        >
          编辑项目
        </NButton>
        <NButton
          v-if="canWrite && project"
          size="small"
          :secondary="project.status === 'archived'"
          @click="toggleArchive"
        >
          {{ project.status === 'archived' ? '恢复项目' : '归档项目' }}
        </NButton>
        <NButton
          v-if="project"
          size="small"
          @click="router.push({ name: 'purchase', query: { tab: 'requests', project_id: project.id } })"
        >
          该项目采购申请
        </NButton>
      </template>
    </PageHeader>

    <ErrorAlert :error="error" title="项目加载失败" />
    <div v-if="error" class="ps-actions" style="margin-top: 10px">
      <NButton size="small" @click="loadProject">重试</NButton>
    </div>
    <div v-if="loading && !project" class="ps-card ps-empty">加载中…</div>

    <template v-if="project">
      <div v-if="actionError" style="margin-bottom: 12px">
        <ErrorAlert :error="actionError" title="操作失败" />
      </div>
      <div v-if="!canWrite" class="ps-hint-box" style="margin-bottom: 12px">
        当前账号没有 BOM 编辑权限（bom.write），项目与 BOM 为只读视图。
      </div>
      <div v-if="project.status === 'archived'" class="ps-hint-box" style="margin-bottom: 12px">
        项目已归档，处于只读状态；恢复项目后才能编辑 BOM 或发布版本。
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>项目信息</span>
          <button type="button" class="ps-link" @click="loadProject">刷新</button>
        </div>
        <dl class="ps-kv">
          <dt>项目编号</dt>
          <dd class="ps-mono">{{ project.code }}</dd>
          <dt>项目名称</dt>
          <dd>{{ project.name }}</dd>
          <dt>负责人</dt>
          <dd>
            <template v-if="project.owner_id">
              {{ project.owner_display_name || project.owner_username || '—' }}
              <span class="ps-muted">（{{ project.owner_username }}）</span>
            </template>
            <span v-else class="ps-muted">未指定</span>
          </dd>
          <dt>描述</dt>
          <dd style="white-space: pre-wrap">{{ project.description || '—' }}</dd>
          <dt>外部资料链接</dt>
          <dd>
            <a
              v-if="project.external_url"
              class="ps-link"
              :href="project.external_url"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ project.external_url }}
            </a>
            <span v-else class="ps-muted">—</span>
          </dd>
          <dt>代码仓库链接</dt>
          <dd>
            <a
              v-if="project.code_url"
              class="ps-link"
              :href="project.code_url"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ project.code_url }}
            </a>
            <span v-else class="ps-muted">—</span>
          </dd>
          <dt>EDA 工程链接</dt>
          <dd>
            <a
              v-if="project.eda_url"
              class="ps-link"
              :href="project.eda_url"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ project.eda_url }}
            </a>
            <span v-else class="ps-muted">—</span>
          </dd>
          <dt>BOM 数量</dt>
          <dd>{{ project.bom_count }}</dd>
          <dt>创建 / 更新时间</dt>
          <dd>{{ formatDateTime(project.created_at) }} / {{ formatDateTime(project.updated_at) }}</dd>
        </dl>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>BOM 与版本</span>
          <NButton
            v-if="canWrite && project.status === 'active'"
            size="small"
            type="primary"
            @click="openBomModal"
          >
            新建 BOM
          </NButton>
        </div>
        <div v-if="project.boms.length" class="ps-stack" style="gap: 12px">
          <div v-for="bom in project.boms" :key="bom.id" class="ps-subcard">
            <div class="ps-row" style="justify-content: space-between">
              <div>
                <RouterLink
                  class="ps-link ps-mono ps-strong"
                  :to="{ name: 'bom-detail', params: { id: bom.id } }"
                >
                  {{ bom.code }}
                </RouterLink>
                <span style="margin-left: 6px">{{ bom.name }}</span>
                <span class="ps-muted" style="margin-left: 6px">
                  {{ bom.version_count }} 个版本 · 类型 {{ bomTypeLabel(bom.bom_type) }} ·
                  当前版本 {{ bom.current_version || '—' }} · {{ bomStatusLabel(bom.status) }}
                </span>
                <StatusTag kind="bomStatus" :value="bom.status" size="small" />
              </div>
              <div class="ps-row">
                <NButton
                  v-if="canWrite"
                  size="tiny"
                  secondary
                  @click="openCopy(bom)"
                >
                  复制 BOM
                </NButton>
                <NButton
                  size="tiny"
                  @click="router.push({ name: 'bom-detail', params: { id: bom.id } })"
                >
                  打开 BOM
                </NButton>
              </div>
            </div>
            <div class="ps-table-wrap" style="margin-top: 8px">
              <table class="ps-table">
                <thead>
                  <tr>
                    <th>版本</th>
                    <th>状态</th>
                    <th class="ps-num">明细数</th>
                    <th>创建</th>
                    <th>发布</th>
                    <th>归档</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="version in bom.versions" :key="version.id">
                    <td class="ps-mono">
                      <RouterLink class="ps-link" :to="versionLink(bom.id, version.id)">
                        {{ version.version }}
                      </RouterLink>
                    </td>
                    <td><StatusTag kind="bomVersion" :value="version.state" /></td>
                    <td class="ps-num">{{ version.item_count }}</td>
                    <td class="ps-nowrap ps-muted">
                      {{ formatDateTime(version.created_at) }} · {{ version.created_by_username || '—' }}
                    </td>
                    <td class="ps-nowrap ps-muted">
                      {{ formatDateTime(version.released_at) }}
                      <template v-if="version.released_by_username">
                        · {{ version.released_by_username }}
                      </template>
                    </td>
                    <td class="ps-nowrap ps-muted">{{ formatDateTime(version.archived_at) }}</td>
                    <td class="ps-nowrap">
                      <RouterLink class="ps-link" :to="versionLink(bom.id, version.id)">
                        查看明细
                      </RouterLink>
                    </td>
                  </tr>
                  <tr v-if="!bom.versions.length">
                    <td colspan="7"><div class="ps-empty">该 BOM 尚无版本</div></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
        <div v-else class="ps-empty">
          暂无 BOM。
          <template v-if="canWrite && project.status === 'active'">
            可点击“新建 BOM”开始维护物料清单。
          </template>
        </div>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>项目出库记录</span>
          <div class="ps-row">
            <span class="ps-muted">按项目关联的库存流水（共 {{ movementsTotal }} 条）</span>
            <RouterLink
              class="ps-link"
              :to="{ name: 'inventory', query: { tab: 'movements', project_id: project.id } }"
            >
              在库存流水中查看
            </RouterLink>
          </div>
        </div>
        <ErrorAlert :error="movementsError" title="项目流水加载失败" />
        <div v-if="movements.length" class="ps-table-wrap" style="margin-top: 8px">
          <table class="ps-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>类型</th>
                <th>物料</th>
                <th class="ps-num">数量变动</th>
                <th>BOM 上下文</th>
                <th>原因</th>
                <th>操作者</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="movement in movements" :key="movement.id">
                <td class="ps-nowrap">{{ formatDateTime(movement.occurred_at) }}</td>
                <td><StatusTag kind="movement" :value="movement.type" /></td>
                <td>
                  <RouterLink
                    class="ps-link ps-mono"
                    :to="{ name: 'part-detail', params: { id: movement.part_id } }"
                  >
                    {{ movement.part_internal_code }}
                  </RouterLink>
                  <div class="ps-muted">{{ movement.part_name }}</div>
                </td>
                <td class="ps-num">
                  {{ formatQuantity(movement.delta_qty, movement.base_unit) }}
                  <div class="ps-muted">
                    {{ formatQuantity(movement.before_qty, movement.base_unit) }} →
                    {{ formatQuantity(movement.after_qty, movement.base_unit) }}
                  </div>
                </td>
                <td class="ps-wrap">
                  <template v-if="movementBomLink(movement)">
                    <RouterLink class="ps-link" :to="movementBomLink(movement)!">
                      {{ movement.bom_code }} {{ movement.bom_name }} · v{{ movement.bom_version }}
                    </RouterLink>
                  </template>
                  <span v-else class="ps-muted">仅关联项目</span>
                </td>
                <td class="ps-wrap">{{ movement.reason || '—' }}</td>
                <td>{{ movement.actor_username ?? '系统' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">
          {{ movementsLoading ? '加载中…' : movementsError ? '加载失败' : '该项目暂无出库记录' }}
        </div>
        <div v-if="movementsTotal > movementPageSize" class="ps-pagination">
          <NPagination
            :page="movementsPage"
            :page-size="movementPageSize"
            :item-count="movementsTotal"
            @update:page="onMovementPage"
          />
        </div>
      </div>
    </template>

    <ProjectFormModal
      v-model:show="editOpen"
      :project="project"
      @saved="onProjectSaved"
    />

    <BomCopyModal
      v-if="copyTarget"
      v-model:show="copyOpen"
      :bom="copyTarget"
      @copied="onBomCopied"
    />

    <NModal
      v-model:show="bomModalOpen"
      preset="card"
      title="新建 BOM"
      :style="{ width: 'min(520px, calc(100vw - 24px))' }"
      :mask-closable="!creatingBom"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="bomError" title="创建 BOM 失败" />
        <div class="ps-field">
          <label class="ps-field-label">BOM 编号（必填）</label>
          <NInput v-model:value="bomForm.code" placeholder="例如 MAIN-V1" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">BOM 名称（必填）</label>
          <NInput v-model:value="bomForm.name" placeholder="例如 主控板物料清单" />
        </div>
        <div class="ps-muted">创建后进入 BOM 页面，可继续创建草稿版本并添加明细。</div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="creatingBom" @click="bomModalOpen = false">取消</NButton>
          <NButton type="primary" :loading="creatingBom" @click="createBom">创建</NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
