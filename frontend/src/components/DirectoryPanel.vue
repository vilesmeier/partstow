<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, NPagination, NSelect, useMessage } from 'naive-ui'

import { directoryApi } from '@/api/endpoints'
import type { Page } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusTag from '@/components/StatusTag.vue'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime } from '@/utils/format'

interface Party {
  id: string
  name: string
  website: string | null
  status: 'active' | 'disabled'
  created_at: string
  updated_at: string
}

const props = defineProps<{ kind: 'manufacturers' | 'suppliers' }>()

const auth = useAuthStore()
const message = useMessage()
const canEdit = computed(() => auth.hasPermission('material.edit'))

const items = ref<Party[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const error = ref<unknown>(null)
const query = reactive({ q: '', status: null as string | null, sort: 'name' })

const modalOpen = ref(false)
const modalError = ref<unknown>(null)
const submitting = ref(false)
const editingId = ref<string | null>(null)
const form = reactive({
  name: '',
  website: '',
  status: 'active' as 'active' | 'disabled',
})

const statusOptions = [
  { label: '启用', value: 'active' },
  { label: '已停用', value: 'disabled' },
]

const title = computed(() => (props.kind === 'manufacturers' ? '制造商' : '供应商'))

async function fetchPage(params: {
  page: number
  page_size: number
  q?: string
  status?: string
  sort?: string
}): Promise<Page<Party>> {
  if (props.kind === 'manufacturers') {
    return (await directoryApi.listManufacturers(params)) as Page<Party>
  }
  return (await directoryApi.listSuppliers(params)) as Page<Party>
}

async function load(nextPage = page.value): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const result = await fetchPage({
      page: nextPage,
      page_size: pageSize.value,
      q: query.q.trim() || undefined,
      status: query.status ?? undefined,
      sort: query.sort,
    })
    items.value = result.items
    total.value = result.total
    page.value = result.page
    if (result.items.length === 0 && result.page > 1 && result.total > 0) {
      await load(result.pages)
    }
  } catch (err) {
    error.value = err
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function search(): void {
  void load(1)
}

function reset(): void {
  query.q = ''
  query.status = null
  query.sort = 'name'
  void load(1)
}

function onPageChange(next: number): void {
  void load(next)
}

function onPageSizeChange(size: number): void {
  pageSize.value = size
  void load(1)
}

function openCreate(): void {
  editingId.value = null
  form.name = ''
  form.website = ''
  form.status = 'active'
  modalError.value = null
  modalOpen.value = true
}

function openEdit(item: Party): void {
  editingId.value = item.id
  form.name = item.name
  form.website = item.website ?? ''
  form.status = item.status
  modalError.value = null
  modalOpen.value = true
}

async function submit(): Promise<void> {
  modalError.value = null
  if (!form.name.trim()) {
    message.warning(`请填写${title.value}名称`)
    return
  }
  const website = form.website.trim()
  if (website && !/^https?:\/\//i.test(website)) {
    message.warning('网站地址须以 http:// 或 https:// 开头')
    return
  }
  submitting.value = true
  try {
    if (props.kind === 'manufacturers') {
      if (editingId.value) {
        await directoryApi.updateManufacturer(editingId.value, {
          name: form.name.trim(),
          website: website || null,
          status: form.status,
        })
      } else {
        await directoryApi.createManufacturer({
          name: form.name.trim(),
          website: website || null,
          status: form.status,
        })
      }
    } else if (editingId.value) {
      await directoryApi.updateSupplier(editingId.value, {
        name: form.name.trim(),
        website: website || null,
        status: form.status,
      })
    } else {
      await directoryApi.createSupplier({
        name: form.name.trim(),
        website: website || null,
        status: form.status,
      })
    }
    message.success(`${title.value}已保存`)
    modalOpen.value = false
    await load(editingId.value ? page.value : 1)
  } catch (err) {
    modalError.value = err
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void load(1)
})

// Defensive: if the parent ever reuses this instance for the other kind,
// reload instead of showing the previous kind's rows.
watch(
  () => props.kind,
  () => {
    query.q = ''
    query.status = null
    items.value = []
    total.value = 0
    page.value = 1
    void load(1)
  },
)
</script>

<template>
  <div>
    <div class="ps-row" style="margin-bottom: 12px">
      <div style="min-width: 180px; flex: 1; max-width: 280px">
        <NInput
          v-model:value="query.q"
          placeholder="按名称搜索"
          clearable
          @keyup.enter="search"
        />
      </div>
      <div style="width: 140px">
        <NSelect
          v-model:value="query.status"
          :options="statusOptions"
          placeholder="全部状态"
          clearable
        />
      </div>
      <NButton type="primary" :loading="loading" @click="search">查询</NButton>
      <NButton @click="reset">重置</NButton>
      <div class="ps-toolbar-spacer" />
      <NButton v-if="canEdit" type="primary" @click="openCreate">
        新建{{ title }}
      </NButton>
    </div>

    <ErrorAlert :error="error" :title="`${title}列表加载失败`" />

    <div class="ps-table-wrap" style="margin-top: 10px">
      <table class="ps-table">
        <thead>
          <tr>
            <th>名称</th>
            <th>网站</th>
            <th>状态</th>
            <th>创建时间</th>
            <th>更新时间</th>
            <th v-if="canEdit">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in items" :key="item.id">
            <td>{{ item.name }}</td>
            <td class="ps-wrap">
              <a
                v-if="item.website"
                class="ps-link"
                :href="item.website"
                target="_blank"
                rel="noopener noreferrer"
              >
                {{ item.website }}
              </a>
              <span v-else class="ps-muted">—</span>
            </td>
            <td><StatusTag kind="active" :value="item.status" /></td>
            <td class="ps-nowrap ps-muted">{{ formatDateTime(item.created_at) }}</td>
            <td class="ps-nowrap ps-muted">{{ formatDateTime(item.updated_at) }}</td>
            <td v-if="canEdit" class="ps-nowrap">
              <button type="button" class="ps-link" @click="openEdit(item)">编辑</button>
            </td>
          </tr>
          <tr v-if="!items.length">
            <td :colspan="canEdit ? 6 : 5">
              <div class="ps-empty">{{ loading ? '加载中…' : `暂无${title}` }}</div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="ps-muted" style="margin-top: 8px">
      已停用的{{ title }}不会出现在新建物料/渠道的可选项中；已有引用保留。列表不提供删除。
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

    <NModal
      v-model:show="modalOpen"
      preset="card"
      :title="editingId ? `编辑${title}` : `新建${title}`"
      :style="{ width: 'min(480px, calc(100vw - 24px))' }"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="modalError" title="保存失败" />
        <div class="ps-field">
          <label class="ps-field-label">名称（必填）</label>
          <NInput v-model:value="form.name" :placeholder="`${title}名称`" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">网站（可选，http/https）</label>
          <NInput v-model:value="form.website" placeholder="https://..." />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">状态</label>
          <NSelect v-model:value="form.status" :options="statusOptions" />
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton @click="modalOpen = false">取消</NButton>
          <NButton type="primary" :loading="submitting" @click="submit">保存</NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
