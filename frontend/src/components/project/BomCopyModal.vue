<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, NSelect, useMessage } from 'naive-ui'

import { bomsApi, projectsApi } from '@/api/endpoints'
import type { BomType, BomView, ProjectView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { bomVersionStateLabel } from '@/utils/format'

const props = defineProps<{ show: boolean; bom: BomView }>()
const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'copied', value: BomView): void
}>()

const message = useMessage()
const projects = ref<ProjectView[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref<unknown>(null)
const form = reactive<{
  project_id: string | null
  code: string
  name: string
  version: string
  source_version_id: string | null
  note: string
  description: string
  bom_type: BomType
}>({
  project_id: null,
  code: '',
  name: '',
  version: 'V1.0',
  source_version_id: null,
  note: '',
  description: '',
  bom_type: 'generic',
})

const projectOptions = ref<{ label: string; value: string }[]>([])
const versionOptions = ref<{ label: string; value: string }[]>([])

function reset(): void {
  form.project_id = props.bom.project_id
  form.code = `${props.bom.code}-COPY`
  form.name = `${props.bom.name}（副本）`
  form.version = 'V1.0'
  form.source_version_id = props.bom.current_version_id ?? props.bom.versions.at(-1)?.id ?? null
  form.note = ''
  form.description = props.bom.description ?? ''
  form.bom_type = props.bom.bom_type
  error.value = null
  versionOptions.value = props.bom.versions.map((version) => ({
    label: `${version.version}（${bomVersionStateLabel(version.state)}）`,
    value: version.id,
  }))
}

async function loadProjects(): Promise<void> {
  loading.value = true
  try {
    const result = await projectsApi.list({ page: 1, page_size: 100, sort: 'code' })
    projects.value = result.items.filter((project) => project.status === 'active')
    projectOptions.value = projects.value.map((project) => ({
      label: `${project.code} · ${project.name}`,
      value: project.id,
    }))
  } catch (err) {
    error.value = err
  } finally {
    loading.value = false
  }
}

async function submit(): Promise<void> {
  if (!form.project_id) {
    message.warning('请选择目标项目')
    return
  }
  if (!form.code.trim() || !form.name.trim() || !form.version.trim()) {
    message.warning('请填写 BOM 编号、名称与版本号')
    return
  }
  saving.value = true
  error.value = null
  try {
    const created = await bomsApi.copy(props.bom.id, {
      project_id: form.project_id,
      code: form.code.trim(),
      name: form.name.trim(),
      version: form.version.trim(),
      source_version_id: form.source_version_id,
      note: form.note.trim() || null,
      description: form.description.trim() || null,
      bom_type: form.bom_type,
    })
    message.success('BOM 副本已创建')
    emit('copied', created)
    emit('update:show', false)
  } catch (err) {
    error.value = err
  } finally {
    saving.value = false
  }
}

watch(
  () => props.show,
  (visible) => {
    if (visible) {
      reset()
      void loadProjects()
    }
  },
)
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    :title="`复制 BOM：${bom.code} · ${bom.name}`"
    :style="{ width: 'min(620px, calc(100vw - 24px))' }"
    :mask-closable="!saving"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <div class="ps-stack" style="gap: 12px">
      <ErrorAlert :error="error" title="复制 BOM 失败" />
      <div class="ps-hint-box">
        复制会创建独立的 BOM 与草稿版本，不会修改源 BOM；源版本已发布的发布快照与原始明细身份会保留以支持追溯。
      </div>
      <div class="ps-field">
        <label class="ps-field-label">目标项目（仅启用项目）</label>
        <NSelect
          v-model:value="form.project_id"
          :options="projectOptions"
          :loading="loading"
          filterable
          placeholder="选择目标项目"
        />
      </div>
      <div class="ps-form-grid">
        <div class="ps-field">
          <label class="ps-field-label">BOM 编号（必填）</label>
          <NInput v-model:value="form.code" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">BOM 名称（必填）</label>
          <NInput v-model:value="form.name" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">新版本号（必填）</label>
          <NInput v-model:value="form.version" />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">复制来源版本（可选）</label>
          <NSelect
            v-model:value="form.source_version_id"
            :options="versionOptions"
            clearable
            placeholder="仅创建空草稿"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">BOM 类型</label>
          <NSelect
            v-model:value="form.bom_type"
            :options="[
              { label: 'PCB', value: 'pcb' },
              { label: '单板', value: 'board' },
              { label: '模块', value: 'module' },
              { label: '整机', value: 'system' },
              { label: '通用', value: 'generic' },
            ]"
          />
        </div>
        <div class="ps-field">
          <label class="ps-field-label">版本说明（可选）</label>
          <NInput v-model:value="form.note" />
        </div>
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton :disabled="saving" @click="emit('update:show', false)">取消</NButton>
        <NButton type="primary" :loading="saving" @click="submit">复制</NButton>
      </div>
    </div>
  </NModal>
</template>
