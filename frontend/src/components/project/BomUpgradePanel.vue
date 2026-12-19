<script setup lang="ts">
import { ref, watch } from 'vue'
import { NButton, NModal, useDialog, useMessage } from 'naive-ui'

import { bomVersionsApi } from '@/api/endpoints'
import type {
  BomItemView,
  BomVersionDiffView,
  SubassemblyUpgradeCandidateView,
  SubassemblyUpgradeView,
} from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { bomVersionStateLabel, formatDateTime, formatQuantity } from '@/utils/format'

const props = defineProps<{
  versionId: string
  revision: number
  canEdit: boolean
}>()

const emit = defineEmits<{ (event: 'saved'): void }>()

const dialog = useDialog()
const message = useMessage()
const upgrades = ref<SubassemblyUpgradeView[]>([])
const loading = ref(false)
const error = ref<unknown>(null)
const applying = ref<string | null>(null)

const diffOpen = ref(false)
const diffLoading = ref(false)
const diffError = ref<unknown>(null)
const diff = ref<BomVersionDiffView | null>(null)
const diffTitle = ref('')

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    upgrades.value = await bomVersionsApi.upgrades(props.versionId)
  } catch (err) {
    error.value = err
    upgrades.value = []
  } finally {
    loading.value = false
  }
}

function itemLabel(item: BomItemView | null): string {
  if (!item) return '—'
  if (item.part) return `${item.part.internal_code} · ${item.part.name}`
  if (item.child_version) return `子 BOM ${item.child_version.bom_code}@${item.child_version.version}`
  return item.raw_mpn ?? item.raw_name ?? '未匹配'
}

async function openDiff(
  row: SubassemblyUpgradeView,
  candidate: SubassemblyUpgradeCandidateView,
): Promise<void> {
  diffOpen.value = true
  diffLoading.value = true
  diffError.value = null
  diff.value = null
  diffTitle.value = `${row.current_child.bom_code} ${row.current_child.version} → ${candidate.version}`
  try {
    diff.value = await bomVersionsApi.diff(
      row.current_child.bom_version_id,
      candidate.bom_version_id,
      1,
    )
  } catch (err) {
    diffError.value = err
  } finally {
    diffLoading.value = false
  }
}

function applyUpgrade(
  row: SubassemblyUpgradeView,
  candidate: SubassemblyUpgradeCandidateView,
): void {
  if (!props.canEdit) return
  dialog.warning({
    title: '升级子 BOM 固定版本',
    content: `将位号 ${row.designators || '—'} 的引用从 ${row.current_child.version} 更新为 ${candidate.version}？变更会立即写入当前草稿版本，发布后不可再修改。`,
    positiveText: '确认升级',
    negativeText: '取消',
    onPositiveClick: async () => {
      applying.value = candidate.bom_version_id
      try {
        await bomVersionsApi.updateItem(props.versionId, row.bom_item_id, {
          child_bom_version_id: candidate.bom_version_id,
          expected_revision: props.revision,
        })
        message.success('子 BOM 固定版本已更新')
        emit('saved')
        await load()
      } catch (err) {
        message.error('升级失败，请检查权限或版本并发状态')
        error.value = err
      } finally {
        applying.value = null
      }
    },
  })
}

watch(
  () => props.versionId,
  () => {
    void load()
  },
  { immediate: true },
)
</script>

<template>
  <div class="ps-card" style="margin-top: 0">
    <div class="ps-section-title">
      <span>子 BOM 版本升级影响</span>
      <NButton size="small" :loading="loading" @click="load">刷新</NButton>
    </div>
    <div class="ps-hint-box" style="margin-bottom: 10px">
      父 BOM 始终固定引用子 BOM 的具体版本。这里列出每个子 BOM 行可用的已发布新版本及差异摘要；仅草稿版本可应用升级，升级不会自动发布父版本。
    </div>
    <ErrorAlert :error="error" title="子 BOM 升级评估失败" />
    <div v-if="loading && !upgrades.length" class="ps-empty">正在评估…</div>
    <div v-if="!upgrades.length && !loading" class="ps-empty">该版本没有子 BOM 行</div>
    <div v-else class="ps-stack" style="gap: 10px">
      <div v-for="row in upgrades" :key="row.bom_item_id" class="ps-subcard">
        <div class="ps-row" style="justify-content: space-between">
          <div>
            <span class="ps-mono">{{ row.designators || '—' }}</span>
            · 当前子 BOM
            <span class="ps-mono">{{ row.current_child.project_code }}/{{ row.current_child.bom_code }}@{{ row.current_child.version }}</span>
            <StatusTag kind="bomVersion" :value="row.current_child.state" />
            <span class="ps-muted">数量 {{ formatQuantity(row.quantity, row.unit) }}</span>
          </div>
        </div>
        <div v-if="row.candidates.length" class="ps-table-wrap" style="margin-top: 8px">
          <table class="ps-table">
            <thead>
              <tr>
                <th>可用版本</th>
                <th>状态</th>
                <th>发布时间</th>
                <th>差异摘要</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="candidate in row.candidates" :key="candidate.bom_version_id">
                <td class="ps-mono">{{ candidate.version }}</td>
                <td>{{ bomVersionStateLabel(candidate.state) }}</td>
                <td>{{ formatDateTime(candidate.released_at) }}</td>
                <td class="ps-wrap">
                  新增 {{ candidate.diff_summary.added }} · 删除 {{ candidate.diff_summary.removed }} · 变更 {{ candidate.diff_summary.changed }} · 未变 {{ candidate.diff_summary.unchanged }}
                </td>
                <td class="ps-nowrap">
                  <NButton size="tiny" secondary @click="openDiff(row, candidate)">查看差异</NButton>
                  <NButton
                    v-if="canEdit"
                    size="tiny"
                    type="primary"
                    secondary
                    style="margin-left: 6px"
                    :loading="applying === candidate.bom_version_id"
                    @click="applyUpgrade(row, candidate)"
                  >
                    升级到此版本
                  </NButton>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-muted" style="margin-top: 6px">暂无更新的已发布版本</div>
      </div>
    </div>
  </div>

  <NModal
    v-model:show="diffOpen"
    preset="card"
    :title="`子 BOM 差异：${diffTitle}`"
    :style="{ width: 'min(1000px, calc(100vw - 24px))' }"
  >
    <div class="ps-stack" style="gap: 12px">
      <ErrorAlert :error="diffError" title="差异加载失败" />
      <div v-if="diffLoading" class="ps-empty">正在计算差异…</div>
      <template v-else-if="diff">
        <div class="ps-row">
          <span class="ps-hint-box">新增 {{ diff.summary.added }}</span>
          <span class="ps-hint-box">删除 {{ diff.summary.removed }}</span>
          <span class="ps-hint-box">变更 {{ diff.summary.changed }}</span>
          <span class="ps-hint-box">未变 {{ diff.summary.unchanged }}</span>
        </div>
        <div v-if="diff.changes.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>变化</th>
                <th>基准</th>
                <th>目标</th>
                <th>变更字段</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(change, index) in diff.changes" :key="index">
                <td>{{ change.change_type }}</td>
                <td class="ps-wrap">
                  {{ change.base?.designators || '—' }}
                  <div class="ps-muted">{{ itemLabel(change.base) }}</div>
                </td>
                <td class="ps-wrap">
                  {{ change.other?.designators || '—' }}
                  <div class="ps-muted">{{ itemLabel(change.other) }}</div>
                </td>
                <td class="ps-wrap">{{ change.changed_fields.join('、') || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">没有行级差异</div>
      </template>
    </div>
  </NModal>
</template>
