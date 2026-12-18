<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, useDialog, useMessage } from 'naive-ui'
import { RouterLink } from 'vue-router'

import { partsApi } from '@/api/endpoints'
import type { AlternativePartView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PartSelect from '@/components/PartSelect.vue'
import StatusTag from '@/components/StatusTag.vue'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{
  partId: string
  canEdit: boolean
}>()

const message = useMessage()
const dialog = useDialog()

const alternatives = ref<AlternativePartView[]>([])
const loading = ref(false)
const listError = ref<unknown>(null)
const actionError = ref<unknown>(null)
const modalOpen = ref(false)
const modalError = ref<unknown>(null)
const submitting = ref(false)
const editingId = ref<string | null>(null)
const form = reactive<{ alternative_part_id: string | null; note: string }>({
  alternative_part_id: null,
  note: '',
})

const editingRow = ref<AlternativePartView | null>(null)

async function load(): Promise<void> {
  loading.value = true
  listError.value = null
  try {
    alternatives.value = await partsApi.alternatives(props.partId)
  } catch (err) {
    listError.value = err
    alternatives.value = []
  } finally {
    loading.value = false
  }
}

function openCreate(): void {
  editingId.value = null
  editingRow.value = null
  form.alternative_part_id = null
  form.note = ''
  modalError.value = null
  modalOpen.value = true
}

function openEdit(row: AlternativePartView): void {
  editingId.value = row.id
  editingRow.value = row
  form.alternative_part_id = row.alternative_part_id
  form.note = row.note ?? ''
  modalError.value = null
  modalOpen.value = true
}

async function submit(): Promise<void> {
  modalError.value = null
  if (!editingId.value && !form.alternative_part_id) {
    message.warning('请选择替代物料')
    return
  }
  submitting.value = true
  try {
    if (editingId.value) {
      await partsApi.updateAlternative(props.partId, editingId.value, {
        note: form.note.trim() || null,
      })
      message.success('替代关系备注已更新')
    } else {
      await partsApi.addAlternative(props.partId, {
        alternative_part_id: form.alternative_part_id as string,
        note: form.note.trim() || null,
      })
      message.success('替代物料已添加')
    }
    modalOpen.value = false
    await load()
  } catch (err) {
    modalError.value = err
  } finally {
    submitting.value = false
  }
}

function removeRow(row: AlternativePartView): void {
  dialog.warning({
    title: '删除替代关系',
    content: `确定删除替代物料“${row.alternative.internal_code} · ${row.alternative.name}”吗？删除后不会影响任何库存。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        await partsApi.deleteAlternative(props.partId, row.id)
        message.success('替代关系已删除')
        await load()
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

watch(
  () => props.partId,
  () => {
    void load()
  },
)

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="ps-card">
    <div class="ps-section-title">
      <span>替代物料</span>
      <NButton v-if="canEdit" size="small" secondary type="primary" @click="openCreate">
        添加替代物料
      </NButton>
    </div>
    <div class="ps-hint-box" style="margin-bottom: 10px">
      替代关系仅作为选型参考，不会增加当前物料的可用库存，也不会自动替换已有 BOM；BOM 中的替换请在草稿版本中手动调整。
    </div>
    <div v-if="actionError" style="margin-bottom: 10px">
      <ErrorAlert :error="actionError" title="替代物料操作失败" />
    </div>
    <ErrorAlert :error="listError" title="替代物料加载失败" />
    <div v-if="listError" class="ps-actions" style="margin-bottom: 10px">
      <NButton size="small" @click="load">重试</NButton>
    </div>
    <div class="ps-table-wrap">
      <table class="ps-table">
        <thead>
          <tr>
            <th>替代物料</th>
            <th>制造商 / 型号</th>
            <th>封装</th>
            <th>状态</th>
            <th>备注</th>
            <th>更新时间</th>
            <th v-if="canEdit">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in alternatives" :key="row.id">
            <td class="ps-wrap">
              <RouterLink
                class="ps-link ps-mono"
                :to="{ name: 'part-detail', params: { id: row.alternative.id } }"
              >
                {{ row.alternative.internal_code }}
              </RouterLink>
              <div>{{ row.alternative.name }}</div>
            </td>
            <td class="ps-wrap">
              {{ row.alternative.manufacturer_name ?? '—' }}
              <div class="ps-muted ps-mono">{{ row.alternative.mpn ?? '—' }}</div>
            </td>
            <td>{{ row.alternative.package ?? '—' }}</td>
            <td><StatusTag kind="part" :value="row.alternative.status" /></td>
            <td class="ps-wrap">{{ row.note ?? '—' }}</td>
            <td class="ps-nowrap ps-muted">{{ formatDateTime(row.updated_at) }}</td>
            <td v-if="canEdit" class="ps-nowrap">
              <div class="ps-actions">
                <button type="button" class="ps-link" @click="openEdit(row)">编辑备注</button>
                <button type="button" class="ps-link" @click="removeRow(row)">删除</button>
              </div>
            </td>
          </tr>
          <tr v-if="!alternatives.length">
            <td :colspan="canEdit ? 7 : 6">
              <div class="ps-empty">{{ loading ? '加载中…' : '暂无替代物料' }}</div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <NModal
      v-model:show="modalOpen"
      preset="card"
      :title="editingId ? '编辑替代关系备注' : '添加替代物料'"
      :style="{ width: 'min(520px, calc(100vw - 24px))' }"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="modalError" title="保存失败" />
        <div class="ps-field">
          <label class="ps-field-label">替代物料</label>
          <div v-if="editingId && editingRow" class="ps-hint-box">
            {{ editingRow.alternative.internal_code }} · {{ editingRow.alternative.name }}
            <span class="ps-muted">
              {{ editingRow.alternative.manufacturer_name ?? '—' }} /
              {{ editingRow.alternative.mpn ?? '—' }}
            </span>
          </div>
          <PartSelect
            v-else
            v-model="form.alternative_part_id"
            :exclude-id="partId"
            placeholder="搜索并选择替代物料（不能选择自身）"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">备注（可选）</label>
          <NInput
            v-model:value="form.note"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 5 }"
            placeholder="例如 兼容替代、需核对耐压参数"
          />
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton :disabled="submitting" @click="modalOpen = false">取消</NButton>
          <NButton type="primary" :loading="submitting" @click="submit">保存</NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
