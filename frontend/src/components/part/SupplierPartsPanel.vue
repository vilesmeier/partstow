<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  NButton,
  NDatePicker,
  NInput,
  NModal,
  NSelect,
  useDialog,
  useMessage,
} from 'naive-ui'

import { directoryApi, partsApi } from '@/api/endpoints'
import type { SupplierPartView, SupplierView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { formatDateTime, formatDate, isoFromMs, msFromIso } from '@/utils/format'

const props = defineProps<{
  partId: string
  supplierParts: SupplierPartView[]
  canEdit: boolean
}>()

const emit = defineEmits<{ (event: 'changed'): void }>()

const message = useMessage()
const dialog = useDialog()

const suppliers = ref<SupplierView[]>([])
const actionError = ref<unknown>(null)
const modalOpen = ref(false)
const modalError = ref<unknown>(null)
const submitting = ref(false)
const editingId = ref<string | null>(null)
const observedAt = ref<number | null>(null)
const form = reactive({ supplier_id: null as string | null, sku: '', url: '' })

const supplierOptions = computed(() =>
  suppliers.value.map((supplier) => ({
    label: supplier.status === 'active' ? supplier.name : `${supplier.name}（已停用）`,
    value: supplier.id,
    disabled: supplier.status !== 'active',
  })),
)

const editingSupplierName = computed(() => {
  if (!editingId.value) return ''
  return props.supplierParts.find((row) => row.id === editingId.value)?.supplier_name ?? ''
})

async function loadSuppliers(): Promise<void> {
  try {
    const page = await directoryApi.listSuppliers({ page: 1, page_size: 100, sort: 'name' })
    suppliers.value = page.items
  } catch {
    suppliers.value = []
  }
}

function openCreate(): void {
  editingId.value = null
  form.supplier_id = null
  form.sku = ''
  form.url = ''
  observedAt.value = null
  modalError.value = null
  modalOpen.value = true
}

function openEdit(row: SupplierPartView): void {
  editingId.value = row.id
  form.supplier_id = row.supplier_id
  form.sku = row.sku
  form.url = row.url ?? ''
  observedAt.value = msFromIso(row.observed_at)
  modalError.value = null
  modalOpen.value = true
}

async function submit(): Promise<void> {
  modalError.value = null
  if (!editingId.value && !form.supplier_id) {
    message.warning('请选择供应商')
    return
  }
  if (!form.sku.trim()) {
    message.warning('请填写供应商 SKU / 商品编号')
    return
  }
  const url = form.url.trim()
  if (url && !/^https?:\/\//i.test(url)) {
    message.warning('商品链接须以 http:// 或 https:// 开头')
    return
  }
  submitting.value = true
  try {
    if (editingId.value) {
      await partsApi.updateSupplierPart(props.partId, editingId.value, {
        sku: form.sku.trim(),
        url: url || null,
        observed_at: isoFromMs(observedAt.value),
      })
      message.success('供应商渠道已更新')
    } else {
      await partsApi.addSupplierPart(props.partId, {
        supplier_id: form.supplier_id as string,
        sku: form.sku.trim(),
        url: url || null,
        observed_at: isoFromMs(observedAt.value),
      })
      message.success('供应商渠道已添加')
    }
    modalOpen.value = false
    emit('changed')
  } catch (err) {
    modalError.value = err
  } finally {
    submitting.value = false
  }
}

function removeRow(row: SupplierPartView): void {
  dialog.warning({
    title: '删除供应商渠道',
    content: `确定删除“${row.supplier_name} / ${row.sku}”吗？`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        await partsApi.deleteSupplierPart(props.partId, row.id)
        message.success('供应商渠道已删除')
        emit('changed')
      } catch (err) {
        actionError.value = err
      }
    },
  })
}

onMounted(() => {
  if (props.canEdit) void loadSuppliers()
})
</script>

<template>
  <div class="ps-card">
    <div class="ps-section-title">
      <span>供应商渠道</span>
      <NButton v-if="canEdit" size="small" secondary type="primary" @click="openCreate">
        添加渠道
      </NButton>
    </div>
    <div v-if="actionError" style="margin-bottom: 10px">
      <ErrorAlert :error="actionError" title="供应商渠道操作失败" />
    </div>
    <div class="ps-table-wrap">
      <table class="ps-table">
        <thead>
          <tr>
            <th>供应商</th>
            <th>SKU / 商品编号</th>
            <th>链接</th>
            <th>最近观察时间</th>
            <th>更新时间</th>
            <th v-if="canEdit">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in supplierParts" :key="row.id">
            <td>{{ row.supplier_name }}</td>
            <td class="ps-mono">{{ row.sku }}</td>
            <td class="ps-wrap">
              <a
                v-if="row.url"
                class="ps-link"
                :href="row.url"
                target="_blank"
                rel="noopener noreferrer"
              >
                {{ row.url }}
              </a>
              <span v-else class="ps-muted">—</span>
            </td>
            <td class="ps-nowrap">{{ formatDateTime(row.observed_at) }}</td>
            <td class="ps-nowrap ps-muted">{{ formatDateTime(row.updated_at) }}</td>
            <td v-if="canEdit" class="ps-nowrap">
              <div class="ps-actions">
                <button type="button" class="ps-link" @click="openEdit(row)">编辑</button>
                <button type="button" class="ps-link" @click="removeRow(row)">删除</button>
              </div>
            </td>
          </tr>
          <tr v-if="!supplierParts.length">
            <td :colspan="canEdit ? 6 : 5">
              <div class="ps-empty">暂无供应商渠道</div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <NModal
      v-model:show="modalOpen"
      preset="card"
      :title="editingId ? '编辑供应商渠道' : '添加供应商渠道'"
      :style="{ width: 'min(520px, calc(100vw - 24px))' }"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="modalError" title="保存失败" />
        <div class="ps-field">
          <label class="ps-field-label">供应商</label>
          <NSelect
            v-if="!editingId"
            v-model:value="form.supplier_id"
            :options="supplierOptions"
            placeholder="选择供应商（仅启用状态可选）"
            filterable
          />
          <div v-else class="ps-hint-box">{{ editingSupplierName }}</div>
        </div>
        <div class="ps-field">
          <label class="ps-field-label">SKU / 商品编号（必填）</label>
          <NInput v-model:value="form.sku" placeholder="供应商商品编号" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">商品链接（可选，http/https）</label>
          <NInput v-model:value="form.url" placeholder="https://..." />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">最近观察时间（可选）</label>
          <NDatePicker
            v-model:value="observedAt"
            type="datetime"
            clearable
            style="width: 100%"
          />
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton @click="modalOpen = false">取消</NButton>
          <NButton type="primary" :loading="submitting" @click="submit">保存</NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
