<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, NSelect, useMessage } from 'naive-ui'

import { projectsApi } from '@/api/endpoints'
import type { ProjectOwnerOptionView, ProjectView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'

const props = defineProps<{
  show: boolean
  project: ProjectView | null
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'saved', project: ProjectView): void
}>()

const message = useMessage()
const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

const owners = ref<ProjectOwnerOptionView[]>([])
const ownersError = ref<unknown>(null)
const modalError = ref<unknown>(null)
const submitting = ref(false)
const form = reactive({
  code: '',
  name: '',
  description: '',
  owner_id: null as string | null,
  external_url: '',
  code_url: '',
  eda_url: '',
})

const ownerOptions = computed(() =>
  owners.value.map((owner) => ({
    label: `${owner.display_name}（${owner.username}）`,
    value: owner.id,
  })),
)

function loadForm(): void {
  const project = props.project
  form.code = project?.code ?? ''
  form.name = project?.name ?? ''
  form.description = project?.description ?? ''
  form.owner_id = project?.owner_id ?? null
  form.external_url = project?.external_url ?? ''
  form.code_url = project?.code_url ?? ''
  form.eda_url = project?.eda_url ?? ''
  modalError.value = null
}

async function loadOwners(): Promise<void> {
  try {
    owners.value = await projectsApi.ownerOptions()
    ownersError.value = null
  } catch (err) {
    owners.value = []
    ownersError.value = err
  }
}

function isValidOptionalUrl(value: string): boolean {
  const text = value.trim()
  return !text || /^https?:\/\/\S+$/i.test(text)
}

function urlOrNull(value: string): string | null {
  return value.trim() || null
}

async function submit(): Promise<void> {
  modalError.value = null
  if (!form.code.trim()) {
    message.warning('请填写项目编号')
    return
  }
  if (!form.name.trim()) {
    message.warning('请填写项目名称')
    return
  }
  for (const [label, value] of [
    ['外部资料链接', form.external_url],
    ['代码仓库链接', form.code_url],
    ['EDA 工程链接', form.eda_url],
  ] as const) {
    if (!isValidOptionalUrl(value)) {
      message.warning(`${label}须以 http:// 或 https:// 开头`)
      return
    }
  }
  const payload = {
    code: form.code.trim(),
    name: form.name.trim(),
    description: form.description.trim() || null,
    owner_id: form.owner_id,
    external_url: urlOrNull(form.external_url),
    code_url: urlOrNull(form.code_url),
    eda_url: urlOrNull(form.eda_url),
  }
  submitting.value = true
  try {
    const saved = props.project
      ? await projectsApi.update(props.project.id, payload)
      : await projectsApi.create(payload)
    message.success(props.project ? '项目已更新' : '项目已创建')
    visible.value = false
    emit('saved', saved)
  } catch (err) {
    modalError.value = err
  } finally {
    submitting.value = false
  }
}

watch(
  () => props.show,
  (show) => {
    if (show) {
      loadForm()
      void loadOwners()
    }
  },
)
</script>

<template>
  <NModal
    v-model:show="visible"
    preset="card"
    :title="project ? '编辑项目' : '新建项目'"
    :style="{ width: 'min(640px, calc(100vw - 24px))' }"
    :mask-closable="!submitting"
  >
    <div class="ps-stack" style="gap: 12px">
      <ErrorAlert :error="modalError" title="保存项目失败" />
      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label">项目编号（必填）</label>
          <NInput v-model:value="form.code" placeholder="例如 PRJ-001" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">项目名称（必填）</label>
          <NInput v-model:value="form.name" placeholder="例如 主控板 V2" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">负责人（可选）</label>
          <NSelect
            v-model:value="form.owner_id"
            :options="ownerOptions"
            placeholder="不指定负责人"
            clearable
            filterable
          />
          <span v-if="ownersError" class="ps-muted" style="color: var(--ps-warning)">
            负责人选项加载失败
          </span>
        </div>
        <div class="ps-field">
          <label class="ps-field-label">外部资料链接（可选，http/https）</label>
          <NInput v-model:value="form.external_url" placeholder="https://..." />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">代码仓库链接（可选，http/https）</label>
          <NInput v-model:value="form.code_url" placeholder="https://..." />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">EDA 工程链接（可选，http/https）</label>
          <NInput v-model:value="form.eda_url" placeholder="https://..." />
        </div>
        <div class="ps-field ps-span-2">
          <label class="ps-field-label">描述（可选）</label>
          <NInput
            v-model:value="form.description"
            type="textarea"
            :autosize="{ minRows: 3, maxRows: 8 }"
          />
        </div>
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="submitting" @click="visible = false">取消</NButton>
        <NButton type="primary" :loading="submitting" @click="submit">
          {{ project ? '保存' : '创建' }}
        </NButton>
      </div>
    </div>
  </NModal>
</template>
