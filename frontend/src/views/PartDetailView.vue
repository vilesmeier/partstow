<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NAlert, NButton, NTag, useDialog, useMessage } from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { partsApi } from '@/api/endpoints'
import type { PartDetail, PartParameterValueView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import AttachmentPanel from '@/components/part/AttachmentPanel.vue'
import SupplierPartsPanel from '@/components/part/SupplierPartsPanel.vue'
import { useAuthStore } from '@/stores/auth'
import { useMetaStore } from '@/stores/meta'
import {
  formatDateTime,
  formatQuantity,
  parameterTypeLabel,
} from '@/utils/format'

const route = useRoute()
const router = useRouter()
const dialog = useDialog()
const message = useMessage()
const auth = useAuthStore()
const meta = useMetaStore()

const partId = computed(() => String(route.params.id ?? ''))
const part = ref<PartDetail | null>(null)
const loading = ref(false)
const error = ref<unknown>(null)
const actionError = ref<unknown>(null)
const canEdit = computed(() => auth.hasPermission('material.edit'))

function parameterValue(param: PartParameterValueView): string {
  if (param.value === null || param.value === undefined) return '未设置'
  if (param.data_type === 'boolean') return param.value ? '是' : '否'
  if (param.data_type === 'number') {
    return formatQuantity(String(param.value), param.value_unit ?? param.base_unit)
  }
  return String(param.value)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  actionError.value = null
  try {
    part.value = await partsApi.get(partId.value)
  } catch (err) {
    error.value = err
    part.value = null
  } finally {
    loading.value = false
  }
}

function confirmArchive(): void {
  const current = part.value
  if (!current) return
  const archiving = current.status !== 'archived'
  dialog.warning({
    title: archiving ? '归档物料' : '恢复物料',
    content: archiving
      ? '归档后物料将从默认列表隐藏，库存与历史流水保留。之后可以恢复。'
      : '恢复后物料将重新出现在列表中。',
    positiveText: archiving ? '归档' : '恢复',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        part.value = archiving
          ? await partsApi.archive(current.id, current.revision)
          : await partsApi.unarchive(current.id, current.revision)
        message.success(archiving ? '物料已归档' : '物料已恢复')
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

function confirmDelete(): void {
  const current = part.value
  if (!current) return
  dialog.warning({
    title: '删除物料',
    content:
      '仅当物料没有任何库存、流水、附件等历史引用时才能删除。删除后无法恢复，确定继续吗？有历史引用的物料请使用归档。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        await partsApi.remove(current.id)
        message.success('物料已删除')
        await router.push({ name: 'parts' })
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

watch(partId, () => {
  void load()
})

onMounted(() => {
  void meta.ensureLoaded()
  void load()
})
</script>

<template>
  <div>
    <PageHeader
      :title="part ? part.internal_code : '物料详情'"
      :subtitle="part ? part.name : '加载中…'"
    >
      <template #extra>
        <NButton size="small" @click="router.push({ name: 'parts' })">返回列表</NButton>
        <StatusTag v-if="part" kind="part" :value="part.status" />
        <NButton
          v-if="canEdit && part"
          size="small"
          type="primary"
          @click="router.push({ name: 'part-edit', params: { id: part.id } })"
        >
          编辑
        </NButton>
        <NButton v-if="canEdit && part" size="small" @click="confirmArchive">
          {{ part.status === 'archived' ? '恢复' : '归档' }}
        </NButton>
        <NButton v-if="canEdit && part" size="small" secondary type="error" @click="confirmDelete">
          删除
        </NButton>
      </template>
    </PageHeader>

    <ErrorAlert :error="error" title="物料加载失败" />
    <div v-if="error" style="margin-top: 10px">
      <NButton size="small" @click="load">重试</NButton>
    </div>

    <div v-if="loading && !part" class="ps-card ps-empty">加载中…</div>

    <template v-if="part">
      <div v-if="actionError" style="margin-bottom: 12px">
        <ErrorAlert :error="actionError" title="操作失败" />
      </div>

      <NAlert
        v-if="part.duplicate_candidates.length"
        type="warning"
        :bordered="false"
        title="发现同制造商同型号的候选物料"
        style="margin-bottom: 12px"
      >
        <div
          v-for="candidate in part.duplicate_candidates"
          :key="candidate.id"
          class="ps-row"
          style="justify-content: flex-start"
        >
          <RouterLink class="ps-link ps-mono" :to="{ name: 'part-detail', params: { id: candidate.id } }">
            {{ candidate.internal_code }}
          </RouterLink>
          <span>{{ candidate.name }}</span>
          <span class="ps-muted">
            {{ candidate.manufacturer_name ?? '无制造商' }} / {{ candidate.mpn ?? '—' }}
          </span>
          <StatusTag kind="part" :value="candidate.status" />
        </div>
        <div class="ps-muted" style="margin-top: 4px">系统不会自动合并候选物料，请人工确认。</div>
      </NAlert>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>基本信息</span>
          <RouterLink
            class="ps-link"
            :to="{ name: 'inventory', query: { tab: 'stock', part_id: part.id } }"
          >
            查看该物料的库存结存
          </RouterLink>
        </div>
        <dl class="ps-kv">
          <dt>名称</dt>
          <dd>{{ part.name }}</dd>
          <dt>内部编号</dt>
          <dd class="ps-mono">{{ part.internal_code }}</dd>
          <dt>分类</dt>
          <dd>{{ part.category_path.join(' / ') }}（{{ part.category_name }}）</dd>
          <dt>制造商</dt>
          <dd>{{ part.manufacturer_name ?? '—' }}</dd>
          <dt>制造商型号（MPN）</dt>
          <dd class="ps-mono">{{ part.mpn ?? '—' }}</dd>
          <dt>封装</dt>
          <dd>{{ part.package ?? '—' }}</dd>
          <dt>计量单位</dt>
          <dd>
            <span class="ps-mono">{{ part.base_unit }}</span>
            <span class="ps-muted">（数量小数位：{{ part.quantity_scale }}）</span>
          </dd>
          <dt>最低库存</dt>
          <dd>{{ formatQuantity(part.min_stock, part.base_unit) }}</dd>
          <dt>可用库存</dt>
          <dd>{{ formatQuantity(part.available_stock, part.base_unit) }}</dd>
          <dt>实物库存（含隔离）</dt>
          <dd>{{ formatQuantity(part.physical_stock, part.base_unit) }}</dd>
          <dt>库存状态</dt>
          <dd><StatusTag kind="stock" :value="part.stock_status" /></dd>
          <dt>标签</dt>
          <dd>
            <div v-if="part.tags.length" class="ps-tag-list">
              <NTag v-for="tag in part.tags" :key="tag" size="small" :bordered="false">
                {{ tag }}
              </NTag>
            </div>
            <span v-else class="ps-muted">—</span>
          </dd>
          <dt>档案状态</dt>
          <dd><StatusTag kind="part" :value="part.status" /></dd>
          <dt>创建时间</dt>
          <dd>{{ formatDateTime(part.created_at) }}</dd>
          <dt>更新时间</dt>
          <dd>{{ formatDateTime(part.updated_at) }}</dd>
          <dt>描述</dt>
          <dd style="white-space: pre-wrap">{{ part.description || '—' }}</dd>
        </dl>
      </div>

      <div class="ps-card">
        <div class="ps-section-title">
          <span>技术参数</span>
          <span class="ps-muted">{{ part.parameters.length }} 项（按当前分类模板）</span>
        </div>
        <div v-if="part.parameters.length" class="ps-table-wrap">
          <table class="ps-table">
            <thead>
              <tr>
                <th>参数</th>
                <th>值</th>
                <th>类型</th>
                <th>必填</th>
                <th>来源分类</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="param in part.parameters" :key="param.definition_id">
                <td>
                  <div>{{ param.label }}</div>
                  <div class="ps-muted ps-mono">{{ param.key }}</div>
                </td>
                <td class="ps-wrap">{{ parameterValue(param) }}</td>
                <td>{{ parameterTypeLabel(param.data_type) }}</td>
                <td>{{ param.required ? '是' : '否' }}</td>
                <td>
                  {{ param.source_category_name }}
                  <span v-if="param.inherited" class="ps-muted">（继承）</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="ps-empty">该分类及其上级分类未定义参数模板</div>
      </div>

      <SupplierPartsPanel
        :part-id="part.id"
        :supplier-parts="part.supplier_parts"
        :can-edit="canEdit"
        @changed="load"
      />

      <AttachmentPanel
        :part-id="part.id"
        :can-edit="canEdit"
        :max-size="meta.uploadMaxSize"
        :allowed-extensions="meta.allowedExtensions"
      />
    </template>
  </div>
</template>
