<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NButton, NInputNumber } from 'naive-ui'
import { RouterLink } from 'vue-router'

import { bomVersionsApi, exportUrl } from '@/api/endpoints'
import type { BomTreeNodeView, BomTreeView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { formatQuantity } from '@/utils/format'

const props = defineProps<{
  versionId: string
  plannedQuantity?: number | null
  revision?: number | null
}>()

const tree = ref<BomTreeView | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)
const expanded = ref<Set<string>>(new Set())
const quantity = ref<number | null>(props.plannedQuantity ?? 1)

interface TreeRow {
  key: string
  item: BomTreeView['root']['items'][number]
  depth: number
  canExpand: boolean
  isExpanded: boolean
}

const rows = computed<TreeRow[]>(() => {
  const result: TreeRow[] = []
  if (!tree.value) return result
  const walk = (node: BomTreeNodeView, depth: number, prefix: string): void => {
    for (const item of node.items) {
      const childId = item.child?.bom_version_id ?? null
      const isExpanded = childId !== null && expanded.value.has(childId)
      const key = `${prefix}/${node.bom_version_id}/${item.id}`
      result.push({
        key,
        item,
        depth,
        canExpand: childId !== null,
        isExpanded,
      })
      if (item.child && isExpanded) walk(item.child, depth + 1, key)
    }
  }
  walk(tree.value.root, 0, 'root')
  return result
})

function collectExpandable(node: BomTreeNodeView, target: Set<string>): void {
  for (const item of node.items) {
    if (item.child) {
      target.add(item.child.bom_version_id)
      collectExpandable(item.child, target)
    }
  }
}

function expandAll(): void {
  if (!tree.value) return
  const next = new Set<string>()
  collectExpandable(tree.value.root, next)
  expanded.value = next
}

function collapseAll(): void {
  expanded.value = new Set()
}

function toggle(row: TreeRow): void {
  const childId = row.item.child?.bom_version_id
  if (!childId) return
  const next = new Set(expanded.value)
  if (next.has(childId)) next.delete(childId)
  else next.add(childId)
  expanded.value = next
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    tree.value = await bomVersionsApi.tree(props.versionId, quantity.value ?? undefined)
    expanded.value = new Set([tree.value.root.bom_version_id])
  } catch (err) {
    error.value = err
    tree.value = null
  } finally {
    loading.value = false
  }
}

function exportHref(format: 'csv' | 'xlsx'): string {
  return exportUrl('bom-hierarchy', {
    bom_version_id: props.versionId,
    format,
  })
}

watch(
  () => [props.versionId, props.revision],
  () => {
    void load()
  },
  { immediate: true },
)
</script>

<template>
  <div class="ps-card" style="margin-top: 0">
    <div class="ps-section-title">
      <span>多级 BOM 树</span>
      <div class="ps-row">
        <NInputNumber
          v-model:value="quantity"
          size="small"
          :min="1"
          :precision="0"
          :show-button="false"
          placeholder="计划数量"
          style="width: 120px"
        />
        <NButton size="small" :loading="loading" @click="load">刷新</NButton>
        <NButton size="small" secondary @click="expandAll">全部展开</NButton>
        <NButton size="small" secondary @click="collapseAll">全部折叠</NButton>
        <NButton size="small" tag="a" :href="exportHref('csv')" secondary>层级 CSV</NButton>
        <NButton size="small" tag="a" :href="exportHref('xlsx')" secondary>层级 XLSX</NButton>
      </div>
    </div>
    <div class="ps-hint-box" style="margin-bottom: 10px">
      每个节点显示其固定子版本与每级数量；子 BOM 只能引用已发布或已归档版本。树节点会显示位号、DNP / 停用状态、单位校验和超限问题，不会把损坏或循环依赖静默当作正常节点。
    </div>
    <ErrorAlert :error="error" title="BOM 树加载失败" />
    <div v-if="loading && !tree" class="ps-empty">正在构建 BOM 树…</div>
    <template v-if="tree">
      <div class="ps-row" style="margin-bottom: 8px">
        <span class="ps-hint-box">
          {{ tree.root.project_code }}/{{ tree.root.bom_code }}@{{ tree.root.version }}
        </span>
        <span class="ps-muted">节点 {{ tree.node_count }} · 最大层级 {{ tree.max_depth }}</span>
        <span v-if="tree.truncated" class="ps-hint-box" style="color: var(--ps-warning)">
          已达到节点上限，树未完全展开
        </span>
      </div>
      <div v-if="tree.issues.length" class="ps-stack" style="gap: 6px; margin-bottom: 10px">
        <div
          v-for="issue in tree.issues"
          :key="`${issue.code}-${issue.bom_version_id}-${issue.path.length}`"
          class="ps-hint-box"
          style="color: var(--ps-warning)"
        >
          {{ issue.message }}
          <span v-if="issue.bom_version_id" class="ps-mono">
            · {{ issue.bom_version_id.slice(0, 8) }}…
          </span>
        </div>
      </div>
      <div v-if="rows.length" class="ps-table-wrap">
        <table class="ps-table">
          <thead>
            <tr>
              <th>层级 / 物料 / 子 BOM</th>
              <th>位号</th>
              <th class="ps-num">数量 / 单位</th>
              <th class="ps-num">每根用量</th>
              <th>标记 / 提示</th>
              <th>固定子版本</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.key">
              <td class="ps-wrap" :style="{ paddingLeft: `${12 + row.depth * 18}px` }">
                <div class="ps-row" style="gap: 6px">
                  <button
                    v-if="row.canExpand"
                    type="button"
                    class="ps-link"
                    :aria-label="row.isExpanded ? '折叠子 BOM' : '展开子 BOM'"
                    @click="toggle(row)"
                  >
                    {{ row.isExpanded ? '▾' : '▸' }}
                  </button>
                  <span v-else class="ps-muted">·</span>
                  <template v-if="row.item.part">
                    <RouterLink
                      class="ps-link ps-mono"
                      :to="{ name: 'part-detail', params: { id: row.item.part.id } }"
                    >
                      {{ row.item.part.internal_code }}
                    </RouterLink>
                    <span>{{ row.item.part.name }}</span>
                  </template>
                  <template v-else-if="row.item.child_version">
                    <RouterLink
                      class="ps-link"
                      :to="{
                        name: 'bom-detail',
                        params: { id: row.item.child_version.bom_id },
                        query: { version: row.item.child_version.bom_version_id },
                      }"
                    >
                      子 BOM {{ row.item.child_version.bom_code }}@{{ row.item.child_version.version }}
                    </RouterLink>
                  </template>
                  <template v-else>
                    <span class="ps-muted">
                      {{ row.item.raw_mpn || row.item.raw_name || row.item.raw_internal_code || '未匹配' }}
                    </span>
                  </template>
                </div>
                <div v-if="row.item.note" class="ps-muted">备注：{{ row.item.note }}</div>
              </td>
              <td class="ps-wrap">{{ row.item.designators || '—' }}</td>
              <td class="ps-num">{{ formatQuantity(row.item.quantity, row.item.unit) }}</td>
              <td class="ps-num">
                <template v-if="row.item.per_root_quantity">
                  {{ formatQuantity(row.item.per_root_quantity, row.item.part?.base_unit ?? row.item.unit) }}
                  <div class="ps-muted">乘数 {{ row.item.root_multiplier }}</div>
                </template>
                <span v-else class="ps-muted">—</span>
              </td>
              <td class="ps-wrap">
                <StatusTag v-if="row.item.dnp" kind="custom" value="DNP" />
                <StatusTag v-if="!row.item.enabled" kind="custom" value="停用" />
                <span v-if="!row.item.dnp && row.item.enabled" class="ps-muted">—</span>
                <div v-for="warning in row.item.warnings" :key="warning" class="ps-muted">
                  {{ warning }}
                </div>
              </td>
              <td class="ps-wrap">
                <template v-if="row.item.child_version">
                  <RouterLink
                    class="ps-link"
                    :to="{
                      name: 'bom-detail',
                      params: { id: row.item.child_version.bom_id },
                      query: { version: row.item.child_version.bom_version_id },
                    }"
                  >
                    {{ row.item.child_version.project_code }}/{{ row.item.child_version.bom_code }}@{{ row.item.child_version.version }}
                  </RouterLink>
                  <StatusTag kind="bomVersion" :value="row.item.child_version.state" />
                </template>
                <span v-else class="ps-muted">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="ps-empty">该 BOM 版本暂无明细</div>
    </template>
  </div>
</template>
