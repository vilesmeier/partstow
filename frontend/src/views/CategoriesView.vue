<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NButton,
  NDynamicTags,
  NInput,
  NInputNumber,
  NModal,
  NSelect,
  NTree,
  useDialog,
  useMessage,
  type TreeOption,
} from 'naive-ui'

import { categoriesApi } from '@/api/endpoints'
import type {
  CategoryView,
  ParameterDataType,
  ParameterDefinitionCreate,
  ParameterDefinitionUpdate,
  ParameterDefinitionView,
} from '@/api/types'
import CategoryTreeSelect from '@/components/CategoryTreeSelect.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import { useAuthStore } from '@/stores/auth'
import { useMetaStore } from '@/stores/meta'
import { parameterTypeLabel } from '@/utils/format'
import { buildTree, descendantIds } from '@/utils/tree'

const auth = useAuthStore()
const meta = useMetaStore()
const message = useMessage()
const dialog = useDialog()

const canEdit = computed(() => auth.hasPermission('material.edit'))

const categories = ref<CategoryView[]>([])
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
  sort_order: 0 as number | null,
})
const saving = ref(false)
const saveError = ref<unknown>(null)

const params = ref<ParameterDefinitionView[]>([])
const paramsLoading = ref(false)
const paramError = ref<unknown>(null)

const createOpen = ref(false)
const createError = ref<unknown>(null)
const createSubmitting = ref(false)
const createForm = reactive({
  parent_id: null as string | null,
  code: '',
  name: '',
  status: 'active' as 'active' | 'disabled',
  sort_order: 0 as number | null,
})

const paramOpen = ref(false)
const paramErrorModal = ref<unknown>(null)
const paramSubmitting = ref(false)
const paramEditing = ref<ParameterDefinitionView | null>(null)
const paramForm = reactive({
  key: '',
  label: '',
  data_type: 'text' as ParameterDataType,
  unit_family: null as string | null,
  scale: 2 as number | null,
  required: false,
  min_value: '',
  max_value: '',
  options: [] as string[],
  description: '',
  sort_order: 0 as number | null,
})

const statusOptions = [
  { label: '启用', value: 'active' },
  { label: '已停用', value: 'disabled' },
]

const dataTypeOptions = [
  { label: '文本', value: 'text' },
  { label: '数值', value: 'number' },
  { label: '布尔', value: 'boolean' },
  { label: '枚举', value: 'enum' },
]

const scaleOptions = Array.from({ length: 10 }, (_, index) => ({
  label: `${index} 位小数`,
  value: index,
}))

const treeData = computed<TreeOption[]>(() => buildTree(categories.value) as TreeOption[])
const selected = computed(() => categories.value.find((item) => item.id === selectedId.value) ?? null)
const selectedKeys = computed(() => (selectedId.value ? [selectedId.value] : []))

const parentExcludedIds = computed(() => {
  if (!selectedId.value) return []
  return [selectedId.value, ...descendantIds(categories.value, selectedId.value)]
})

const unitFamilyOptions = computed(() =>
  meta.unitFamilies.map((family) => ({
    label: `${family.name}（基础单位 ${family.canonical_unit}）`,
    value: family.name,
  })),
)

function resetEditForm(category: CategoryView): void {
  editForm.parent_id = category.parent_id
  editForm.code = category.code
  editForm.name = category.name
  editForm.status = category.status
  editForm.sort_order = category.sort_order
}

async function loadParams(): Promise<void> {
  if (!selectedId.value) {
    params.value = []
    return
  }
  paramsLoading.value = true
  paramError.value = null
  try {
    params.value = await categoriesApi.parameters(selectedId.value)
  } catch (err) {
    paramError.value = err
    params.value = []
  } finally {
    paramsLoading.value = false
  }
}

async function loadCategories(selectId?: string): Promise<void> {
  loading.value = true
  listError.value = null
  try {
    const data = await categoriesApi.list()
    categories.value = data
    treeKey.value += 1
    const exists = (id: string | null) => Boolean(id && data.some((item) => item.id === id))
    if (selectId && exists(selectId)) {
      selectedId.value = selectId
    } else if (!exists(selectedId.value)) {
      selectedId.value = data.length ? data[0].id : null
    }
    await loadParams()
  } catch (err) {
    listError.value = err
    categories.value = []
    selectedId.value = null
    params.value = []
  } finally {
    loading.value = false
  }
}

function onSelectKeys(keys: Array<string | number>): void {
  const first = keys[0]
  selectedId.value = typeof first === 'string' ? first : null
  saveError.value = null
  void loadParams()
}

watch(selected, (category) => {
  if (category) resetEditForm(category)
  saveError.value = null
})

async function saveCategory(): Promise<void> {
  const current = selected.value
  if (!current) return
  saveError.value = null
  if (!editForm.code.trim()) {
    message.warning('请填写分类编码')
    return
  }
  if (!editForm.name.trim()) {
    message.warning('请填写分类名称')
    return
  }
  saving.value = true
  try {
    await categoriesApi.update(current.id, {
      parent_id: editForm.parent_id,
      code: editForm.code.trim(),
      name: editForm.name.trim(),
      status: editForm.status,
      sort_order: editForm.sort_order ?? 0,
    })
    message.success('分类已保存')
    await loadCategories(current.id)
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
  createForm.sort_order = 0
  createError.value = null
  createOpen.value = true
}

async function submitCreate(): Promise<void> {
  createError.value = null
  if (!createForm.code.trim()) {
    message.warning('请填写分类编码')
    return
  }
  if (!createForm.name.trim()) {
    message.warning('请填写分类名称')
    return
  }
  createSubmitting.value = true
  try {
    const created = await categoriesApi.create({
      parent_id: createForm.parent_id ?? null,
      code: createForm.code.trim(),
      name: createForm.name.trim(),
      status: createForm.status,
      sort_order: createForm.sort_order ?? 0,
    })
    message.success('分类已创建')
    createOpen.value = false
    await loadCategories(created.id)
  } catch (err) {
    createError.value = err
  } finally {
    createSubmitting.value = false
  }
}

function openCreateParam(): void {
  paramEditing.value = null
  paramForm.key = ''
  paramForm.label = ''
  paramForm.data_type = 'text'
  paramForm.unit_family = null
  paramForm.scale = 2
  paramForm.required = false
  paramForm.min_value = ''
  paramForm.max_value = ''
  paramForm.options = []
  paramForm.description = ''
  paramForm.sort_order = 0
  paramErrorModal.value = null
  paramOpen.value = true
}

function openEditParam(def: ParameterDefinitionView): void {
  paramEditing.value = def
  paramForm.key = def.key
  paramForm.label = def.label
  paramForm.data_type = def.data_type
  paramForm.unit_family = def.unit_family
  paramForm.scale = def.scale ?? 2
  paramForm.required = def.required
  paramForm.min_value = def.min_value ?? ''
  paramForm.max_value = def.max_value ?? ''
  paramForm.options = [...def.options]
  paramForm.description = def.description ?? ''
  paramForm.sort_order = def.sort_order
  paramErrorModal.value = null
  paramOpen.value = true
}

async function submitParam(): Promise<void> {
  const category = selected.value
  if (!category) return
  paramErrorModal.value = null
  if (!paramEditing.value && !paramForm.key.trim()) {
    message.warning('请填写参数键（key）')
    return
  }
  if (!paramForm.label.trim()) {
    message.warning('请填写参数显示名称')
    return
  }
  const dataType = paramForm.data_type
  if (!paramEditing.value && dataType === 'number' && paramForm.scale === null) {
    message.warning('数值参数需要选择小数位数')
    return
  }
  if (dataType === 'enum') {
    const cleaned = paramForm.options.map((option) => option.trim()).filter(Boolean)
    if (!cleaned.length) {
      message.warning('枚举参数至少需要一个选项')
      return
    }
    if (new Set(cleaned).size !== cleaned.length) {
      message.warning('枚举选项不能重复')
      return
    }
  }
  paramSubmitting.value = true
  try {
    if (paramEditing.value) {
      const payload: ParameterDefinitionUpdate = {
        label: paramForm.label.trim(),
        required: paramForm.required,
        description: paramForm.description.trim() || null,
        sort_order: paramForm.sort_order ?? 0,
      }
      if (dataType === 'number') {
        payload.min_value = paramForm.min_value.trim() || null
        payload.max_value = paramForm.max_value.trim() || null
      } else {
        payload.min_value = null
        payload.max_value = null
        payload.options =
          dataType === 'enum'
            ? paramForm.options.map((option) => option.trim()).filter(Boolean)
            : null
      }
      await categoriesApi.updateParameter(category.id, paramEditing.value.id, payload)
      message.success('参数定义已更新')
    } else {
      const family = meta.unitFamilies.find((item) => item.name === paramForm.unit_family) ?? null
      const payload: ParameterDefinitionCreate = {
        key: paramForm.key.trim(),
        label: paramForm.label.trim(),
        data_type: dataType,
        required: paramForm.required,
        description: paramForm.description.trim() || null,
        sort_order: paramForm.sort_order ?? 0,
      }
      if (dataType === 'number') {
        payload.unit_family = family?.name ?? null
        payload.base_unit = family?.canonical_unit ?? null
        payload.scale = paramForm.scale ?? 0
        payload.min_value = paramForm.min_value.trim() || null
        payload.max_value = paramForm.max_value.trim() || null
      } else if (dataType === 'enum') {
        payload.options = paramForm.options.map((option) => option.trim()).filter(Boolean)
      }
      await categoriesApi.createParameter(category.id, payload)
      message.success('参数定义已创建')
    }
    paramOpen.value = false
    await loadParams()
  } catch (err) {
    paramErrorModal.value = err
  } finally {
    paramSubmitting.value = false
  }
}

function deleteParam(def: ParameterDefinitionView): void {
  const category = selected.value
  if (!category) return
  dialog.warning({
    title: '删除参数定义',
    content: `确定删除“${def.label}（${def.key}）”吗？如已有物料使用该参数，服务端会拒绝删除。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      paramError.value = null
      try {
        await categoriesApi.deleteParameter(category.id, def.id)
        message.success('参数定义已删除')
        await loadParams()
      } catch (err) {
        paramError.value = err
      }
    },
  })
}

onMounted(async () => {
  void meta.ensureLoaded()
  await loadCategories()
})
</script>

<template>
  <div>
    <PageHeader
      title="分类"
      subtitle="树状分类定义物料适用的动态参数模板；子分类继承上级参数。分类不提供硬删除，请使用停用。"
    >
      <template #extra>
        <NButton :loading="loading" @click="loadCategories()">刷新</NButton>
      </template>
    </PageHeader>

    <ErrorAlert :error="listError" title="分类加载失败" />

    <div class="ps-tree-layout" style="margin-top: 12px">
      <div class="ps-tree-panel">
        <NInput v-model:value="search" size="small" clearable placeholder="搜索分类名称或编码" />
        <div class="ps-actions" style="margin-top: 8px">
          <NButton v-if="canEdit" size="small" type="primary" @click="openCreate(null)">
            新建根分类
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
          <div v-if="!categories.length && !loading" class="ps-empty">暂无分类</div>
        </div>
      </div>

      <div v-if="selected" class="ps-stack">
        <div class="ps-card">
          <div class="ps-section-title">
            <span>分类信息</span>
            <StatusTag kind="active" :value="selected.status" />
          </div>
          <div class="ps-form-grid">
            <div class="ps-field">
              <label class="ps-field-label" for="cat-code">分类编码</label>
              <NInput :input-props="{ id: 'cat-code' }" v-model:value="editForm.code" :disabled="!canEdit" />
            </div>
            <div class="ps-field">
              <label class="ps-field-label" for="cat-name">分类名称</label>
              <NInput :input-props="{ id: 'cat-name' }" v-model:value="editForm.name" :disabled="!canEdit" />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">上级分类（留空为根分类）</label>
              <CategoryTreeSelect
                v-model="editForm.parent_id"
                :excluded-ids="parentExcludedIds"
                :disabled="!canEdit"
                placeholder="无（根分类）"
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
            路径：{{ selected.path.join(' / ') }} · 直接子分类 {{ selected.child_count }} 个 ·
            直接关联物料 {{ selected.part_count }} 个
          </div>
          <div v-if="saveError" style="margin-top: 10px">
            <ErrorAlert :error="saveError" title="保存分类失败" />
          </div>
          <div class="ps-actions" style="margin-top: 12px">
            <NButton v-if="canEdit" type="primary" :loading="saving" @click="saveCategory">
              保存分类
            </NButton>
            <NButton v-if="canEdit" @click="openCreate(selected.id)">
              在此分类下新建子分类
            </NButton>
            <span v-if="!canEdit" class="ps-muted">当前账号无物料编辑权限，仅可查看。</span>
          </div>
        </div>

        <div class="ps-card">
          <div class="ps-section-title">
            <span>参数模板（生效列表，含继承）</span>
            <div class="ps-actions">
              <NButton
                v-if="canEdit && selected.status === 'active'"
                size="small"
                type="primary"
                @click="openCreateParam"
              >
                新建参数
              </NButton>
              <NButton size="small" :loading="paramsLoading" @click="loadParams">刷新</NButton>
            </div>
          </div>
          <div v-if="selected.status !== 'active' && canEdit" class="ps-hint-box" style="margin-bottom: 10px">
            分类已停用，不能新增或修改本分类的参数定义。
          </div>
          <ErrorAlert :error="paramError" title="参数模板加载失败" />
          <div class="ps-table-wrap" style="margin-top: 8px">
            <table class="ps-table">
              <thead>
                <tr>
                  <th>参数</th>
                  <th>类型</th>
                  <th>单位 / 小数位</th>
                  <th>必填</th>
                  <th>范围</th>
                  <th>枚举选项</th>
                  <th>来源</th>
                  <th v-if="canEdit">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="def in params" :key="def.id">
                  <td>
                    <div>{{ def.label }}</div>
                    <div class="ps-muted ps-mono">{{ def.key }}</div>
                    <div v-if="def.description" class="ps-muted">{{ def.description }}</div>
                  </td>
                  <td>{{ parameterTypeLabel(def.data_type) }}</td>
                  <td>
                    <template v-if="def.data_type === 'number'">
                      {{ def.unit_family ?? '无单位族' }} · 基础 {{ def.base_unit ?? '—' }} ·
                      {{ def.scale ?? '—' }} 位小数
                    </template>
                    <span v-else class="ps-muted">—</span>
                  </td>
                  <td>{{ def.required ? '是' : '否' }}</td>
                  <td>
                    <template v-if="def.data_type === 'number'">
                      {{ def.min_value ?? '—' }} ~ {{ def.max_value ?? '—' }}
                    </template>
                    <span v-else class="ps-muted">—</span>
                  </td>
                  <td>{{ def.options.length ? def.options.join('、') : '—' }}</td>
                  <td>
                    <span v-if="def.inherited">继承自 {{ def.source_category_name }}</span>
                    <span v-else>本分类定义</span>
                  </td>
                  <td v-if="canEdit" class="ps-nowrap">
                    <div v-if="!def.inherited" class="ps-actions">
                      <button type="button" class="ps-link" @click="openEditParam(def)">编辑</button>
                      <button type="button" class="ps-link" @click="deleteParam(def)">删除</button>
                    </div>
                    <span v-else class="ps-muted">继承项</span>
                  </td>
                </tr>
                <tr v-if="!params.length">
                  <td :colspan="canEdit ? 8 : 7">
                    <div class="ps-empty">
                      {{ paramsLoading ? '加载中…' : '该分类及其上级分类暂无参数模板' }}
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div v-else class="ps-card">
        <div class="ps-empty">请选择左侧分类查看详情</div>
      </div>
    </div>

    <NModal
      v-model:show="createOpen"
      preset="card"
      title="新建分类"
      :style="{ width: 'min(520px, calc(100vw - 24px))' }"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="createError" title="创建分类失败" />
        <div class="ps-field">
          <label class="ps-field-label">分类编码（必填）</label>
          <NInput v-model:value="createForm.code" placeholder="例如 mosfet" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">分类名称（必填）</label>
          <NInput v-model:value="createForm.name" placeholder="例如 MOSFET" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">上级分类（留空为根分类）</label>
          <CategoryTreeSelect v-model="createForm.parent_id" placeholder="无（根分类）" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">状态</label>
          <NSelect v-model:value="createForm.status" :options="statusOptions" />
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

    <NModal
      v-model:show="paramOpen"
      preset="card"
      :title="paramEditing ? '编辑参数定义' : '新建参数定义'"
      :style="{ width: 'min(620px, calc(100vw - 24px))' }"
    >
      <div class="ps-stack" style="gap: 12px">
        <ErrorAlert :error="paramErrorModal" title="保存参数定义失败" />
        <div class="ps-form-grid">
          <div class="ps-field">
            <label class="ps-field-label">参数键（key，创建后不可改）</label>
            <NInput
              v-model:value="paramForm.key"
              :disabled="Boolean(paramEditing)"
              placeholder="例如 vds"
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">显示名称</label>
            <NInput v-model:value="paramForm.label" placeholder="例如 漏源电压 Vds" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">数据类型</label>
            <NSelect
              v-model:value="paramForm.data_type"
              :options="dataTypeOptions"
              :disabled="Boolean(paramEditing)"
            />
          </div>
          <template v-if="paramForm.data_type === 'number'">
            <div class="ps-field">
              <label class="ps-field-label">单位族（可选）</label>
              <NSelect
                v-model:value="paramForm.unit_family"
                :options="unitFamilyOptions"
                :disabled="Boolean(paramEditing)"
                placeholder="无单位（纯数值）"
                clearable
              />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">小数位数（数值参数必填）</label>
              <NSelect
                v-model:value="paramForm.scale"
                :options="scaleOptions"
                :disabled="Boolean(paramEditing)"
              />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">最小值（按基础单位，可空）</label>
              <NInput v-model:value="paramForm.min_value" placeholder="十进制字符串" />
            </div>
            <div class="ps-field">
              <label class="ps-field-label">最大值（按基础单位，可空）</label>
              <NInput v-model:value="paramForm.max_value" placeholder="十进制字符串" />
            </div>
          </template>
          <div v-if="paramForm.data_type === 'enum'" class="ps-field ps-span-2">
            <label class="ps-field-label">枚举选项（至少一个）</label>
            <NDynamicTags v-model:value="paramForm.options" />
          </div>
        </div>
        <div class="ps-row">
          <NButton
            size="small"
            :type="paramForm.required ? 'primary' : 'default'"
            @click="paramForm.required = !paramForm.required"
          >
            {{ paramForm.required ? '必填：是' : '必填：否' }}
          </NButton>
          <div class="ps-field" style="width: 160px">
            <label class="ps-field-label">排序值</label>
            <NInputNumber
              v-model:value="paramForm.sort_order"
              :min="-32768"
              :max="32767"
              :precision="0"
              style="width: 100%"
            />
          </div>
        </div>
        <div class="ps-field">
          <label class="ps-field-label">说明（可选）</label>
          <NInput v-model:value="paramForm.description" placeholder="参数含义、测试条件等" />
        </div>
        <div v-if="paramForm.data_type === 'number'" class="ps-muted">
          单位族决定可选单位与基础单位换算，服务端会按基础单位保存；编辑时不能修改类型、单位族与小数位。
        </div>
        <div class="ps-actions" style="justify-content: flex-end">
          <NButton @click="paramOpen = false">取消</NButton>
          <NButton type="primary" :loading="paramSubmitting" @click="submitParam">保存</NButton>
        </div>
      </div>
    </NModal>
  </div>
</template>
