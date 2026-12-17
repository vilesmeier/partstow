<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NButton,
  NInput,
  NInputNumber,
  NModal,
  NSelect,
  NTree,
  useMessage,
  type TreeOption,
} from 'naive-ui'

import { locationsApi } from '@/api/endpoints'
import type { LocationView } from '@/api/types'
import LocationTreeSelect from '@/components/LocationTreeSelect.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import { useAuthStore } from '@/stores/auth'
import { buildTree, descendantIds } from '@/utils/tree'

const auth = useAuthStore()
const message = useMessage()
const canEdit = computed(() => auth.hasPermission('material.edit'))

const locations = ref<LocationView[]>([])
const loading = ref(false)
const listError = ref<unknown>(null)
const treeKey = ref(0)
const search = ref('')
const selectedId = ref<string | null>(null)

const editForm = reactive({
  parent_id: null as string | null,
  code: '',
  name: '',
  status: 'active' as 'active' | 'disabled',
  availability: 'normal' as 'normal' | 'quarantine',
  sort_order: 0 as number | null,
})
const saving = ref(false)
const saveError = ref<unknown>(null)

const createOpen = ref(false)
const createError = ref<unknown>(null)
const createSubmitting = ref(false)
const createForm = reactive({
  parent_id: null as string | null,
  code: '',
  name: '',
  status: 'active' as 'active' | 'disabled',
  availability: 'normal' as 'normal' | 'quarantine',
  sort_order: 0 as number | null,
})

const statusOptions = [
  { label: '启用', value: 'active' },
  { label: '已停用', value: 'disabled' },
]

const availabilityOptions = [
  { label: '正常可用（计入可用量）', value: 'normal' },
  { label: '隔离（计入实物总量，不计可用量）', value: 'quarantine' },
]

const treeData = computed<TreeOption[]>(() => buildTree(locations.value) as TreeOption[])
const selected = computed(() => locations.value.find((item) => item.id === selectedId.value) ?? null)
const selectedKeys = computed(() => (selectedId.value ? [selectedId.value] : []))
const parentExcludedIds = computed(() => {
  if (!selectedId.value) return []
  return [selectedId.value, ...descendantIds(locations.value, selectedId.value)]
})

function resetEditForm(location: LocationView): void {
  editForm.parent_id = location.parent_id
  editForm.code = location.code
  editForm.name = location.name
  editForm.status = location.status
  editForm.availability = location.availability
  editForm.sort_order = location.sort_order
}

async function loadLocations(selectId?: string): Promise<void> {
  loading.value = true
  listError.value = null
  try {
    const data = await locationsApi.list()
    locations.value = data
    treeKey.value += 1
    const exists = (id: string | null) => Boolean(id && data.some((item) => item.id === id))
    if (selectId && exists(selectId)) {
      selectedId.value = selectId
    } else if (!exists(selectedId.value)) {
      selectedId.value = data.length ? data[0].id : null
    }
  } catch (err) {
    listError.value = err
    locations.value = []
    selectedId.value = null
  } finally {
    loading.value = false
  }
}

function onSelectKeys(keys: Array<string | number>): void {
  const first = keys[0]
  selectedId.value = typeof first === 'string' ? first : null
  saveError.value = null
}

watch(selected, (location) => {
  if (location) resetEditForm(location)
  saveError.value = null
})

async function saveLocation(): Promise<void> {
  const current = selected.value
  if (!current) return
  saveError.value = null
  if (!editForm.code.trim()) {
    message.warning('请填写库位编码')
    return
  }
  if (!editForm.name.trim()) {
    message.warning('请填写库位名称')
    return
  }
  saving.value = true
  try {
    await locationsApi.update(current.id, {
      parent_id: editForm.parent_id,
      code: editForm.code.trim(),
      name: editForm.name.trim(),
      status: editForm.status,
      availability: editForm.availability,
      sort_order: editForm.sort_order ?? 0,
    })
    message.success('库位已保存')
    await loadLocations(current.id)
  } catch (err) {
    saveError.value = err
  } finally {
    saving.value = false
  }
}

function openCreate(parentId: string | null): void {
  createForm.parent_id = parentId
  createForm.code = ''
  createForm.name = ''
  createForm.status = 'active'
  createForm.availability = 'normal'
  createForm.sort_order = 0
  createError.value = null
  createOpen.value = true
}

async function submitCreate(): Promise<void> {
  createError.value = null
  if (!createForm.code.trim()) {
    message.warning('请填写库位编码')
    return
  }
  if (!createForm.name.trim()) {
    message.warning('请填写库位名称')
    return
  }
  createSubmitting.value = true
  try {
    const created = await locationsApi.create({
      parent_id: createForm.parent_id ?? null,
      code: createForm.code.trim(),
      name: createForm.name.trim(),
      status: createForm.status,
      availability: createForm.availability,
      sort_order: createForm.sort_order ?? 0,
    })
    message.success('库位已创建')
    createOpen.value = false
    await loadLocations(created.id)
  } catch (err) {
    createError.value = err
  } finally {
    createSubmitting.value = false
  }
}

onMounted(() => {
  void loadLocations()
})
</script>

<template>
  <div>
    <PageHeader
      title="库位"
      subtitle="按“实验室 → 柜 → 抽屉 → 料盒”等层级维护物理库位。隔离库位中的库存计入实物总量但不计入可用量。"
    >
      <template #extra>
        <NButton :loading="loading" @click="loadLocations()">刷新</NButton>
      </template>
    </PageHeader>

    <ErrorAlert :error="listError" title="库位加载失败" />

    <div class="ps-tree-layout" style="margin-top: 12px">
      <div class="ps-tree-panel">
        <NInput v-model:value="search" size="small" clearable placeholder="搜索库位名称或编码" />
        <div class="ps-actions" style="margin-top: 8px">
          <NButton v-if="canEdit" size="small" type="primary" @click="openCreate(null)">
            新建根库位
          </NButton>
        </div>
        <div class="ps-tree-scroll">
          <NTree
            :key="treeKey"
            :data="treeData"
            block-line
            selectable
            default-expand-all
            :pattern="search.trim()"
            :show-irrelevant-nodes="false"
            :selected-keys="selectedKeys"
            @update:selected-keys="onSelectKeys"
          />
          <div v-if="!locations.length && !loading" class="ps-empty">暂无库位</div>
        </div>
      </div>

      <div v-if="selected" class="ps-stack">
        <div class="ps-card">
          <div class="ps-section-title">
            <span>库位信息</span>
            <div class="ps-actions">
              <StatusTag kind="availability" :value="selected.availability" />
              <StatusTag kind="active" :value="selected.status" />
            </div>
          </div>
          <div class="ps-form-grid">
            <div class="ps-field">
              <label class="ps-field-label" for="loc-code">库位编码</label>
              <NInput :input-props="{ id: 'loc-code' }" v-model:value="editForm.code" :disabled="!canEdit" />
            </div>
            <div class="ps-field">
              <label class="ps-field-label" for="loc-name">库位名称</label>
              <NInput :input-props="{ id: 'loc-name' }" v-model:value="editForm.name" :disabled="!canEdit" />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">上级库位（留空为根库位）</label>
              <LocationTreeSelect
                v-model="editForm.parent_id"
                :excluded-ids="parentExcludedIds"
                :disabled="!canEdit"
                placeholder="无（根库位）"
              />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">状态</label>
              <NSelect
                v-model:value="editForm.status"
                :options="statusOptions"
                :disabled="!canEdit"
              />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">可用性</label>
              <NSelect
                v-model:value="editForm.availability"
                :options="availabilityOptions"
                :disabled="!canEdit || selected.has_stock"
              />
              <span v-if="selected.has_stock" class="ps-muted">
                该库位仍有库存，需先移出库存才能更改可用性或停用。
              </span>
            </div>
            <div class="ps-field">
              <label class="ps-field-label">排序值（越小越靠前）</label>
              <NInputNumber
                v-model:value="editForm.sort_order"
                :min="-32768"
                :max="32767"
                :precision="0"
                :disabled="!canEdit"
                style="width: 100%"
              />
            </div>
          </div>
          <div class="ps-muted" style="margin-top: 8px">
            路径：{{ selected.path.join(' / ') }} · 直接子库位 {{ selected.child_count }} 个 ·
            {{ selected.has_stock ? '存在库存' : '无库存' }}
          </div>
          <div v-if="saveError" style="margin-top: 10px">
            <ErrorAlert :error="saveError" title="保存库位失败" />
          </div>
          <div class="ps-actions" style="margin-top: 12px">
            <NButton v-if="canEdit" type="primary" :loading="saving" @click="saveLocation">
              保存库位
            </NButton>
            <NButton v-if="canEdit" @click="openCreate(selected.id)">在此库位下新建子库位</NButton>
            <span v-if="!canEdit" class="ps-muted">当前账号无物料编辑权限，仅可查看。</span>
          </div>
        </div>
      </div>

      <div v-else class="ps-card">
        <div class="ps-empty">请选择左侧库位查看详情</div>
      </div>
    </div>

    <NModal
      v-model:show="createOpen"
      preset="card"
      title="新建库位"
      :style="{ width: 'min(520px, calc(100vw - 24px))' }"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="createError" title="创建库位失败" />
        <div class="ps-field">
          <label class="ps-field-label">库位编码（必填）</label>
          <NInput v-model:value="createForm.code" placeholder="例如 A-01-02" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">库位名称（必填）</label>
          <NInput v-model:value="createForm.name" placeholder="例如 抽屉 2" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">上级库位（留空为根库位）</label>
          <LocationTreeSelect v-model="createForm.parent_id" placeholder="无（根库位）" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">状态</label>
          <NSelect v-model:value="createForm.status" :options="statusOptions" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">可用性</label>
          <NSelect v-model:value="createForm.availability" :options="availabilityOptions" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">排序值</label>
          <NInputNumber
            v-model:value="createForm.sort_order"
            :min="-32768"
            :max="32767"
            :precision="0"
            style="width: 100%"
          />
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton @click="createOpen = false">取消</NButton>
          <NButton type="primary" :loading="createSubmitting" @click="submitCreate">创建</NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
