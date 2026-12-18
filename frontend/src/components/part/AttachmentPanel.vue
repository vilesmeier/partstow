<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, NTag, useDialog, useMessage } from 'naive-ui'

import { attachmentsApi } from '@/api/endpoints'
import type { AttachmentView } from '@/api/types'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { formatDateTime, formatFileSize } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    partId: string
    canEdit: boolean
    maxSize?: number
    allowedExtensions?: string[]
  }>(),
  { maxSize: 0, allowedExtensions: () => [] },
)

const message = useMessage()
const dialog = useDialog()

const attachments = ref<AttachmentView[]>([])
const loading = ref(false)
const listError = ref<unknown>(null)
const actionError = ref<unknown>(null)
const submitting = ref(false)
const mode = ref<'file' | 'link'>('file')
const fileInputKey = ref(0)
const fileForm = reactive<{ file: File | null; title: string; doc_type: string; note: string }>({
  file: null,
  title: '',
  doc_type: '',
  note: '',
})
const linkForm = reactive({ title: '', url: '', doc_type: '', note: '' })
const previewAttachment = ref<AttachmentView | null>(null)
const previewOpen = computed({
  get: () => previewAttachment.value !== null,
  set: (value: boolean) => {
    if (!value) previewAttachment.value = null
  },
})
const previewIsImage = computed(
  () => previewAttachment.value?.mime?.toLowerCase().startsWith('image/') ?? false,
)

function canPreview(attachment: AttachmentView): boolean {
  if (attachment.kind !== 'file' || !attachment.previewable) return false
  const mime = (attachment.mime ?? '').toLowerCase()
  return mime.startsWith('image/') || mime === 'application/pdf'
}

function previewUrl(attachmentId: string): string {
  return attachmentsApi.previewUrl(attachmentId)
}

function openPreview(attachment: AttachmentView): void {
  if (!canPreview(attachment)) return
  previewAttachment.value = attachment
}

const acceptAttr = () =>
  props.allowedExtensions.length ? props.allowedExtensions.join(',') : undefined

async function load(): Promise<void> {
  loading.value = true
  listError.value = null
  try {
    attachments.value = await attachmentsApi.list(props.partId)
  } catch (err) {
    listError.value = err
    attachments.value = []
  } finally {
    loading.value = false
  }
}

function onFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  if (!file) {
    fileForm.file = null
    return
  }
  if (props.maxSize > 0 && file.size > props.maxSize) {
    message.warning(`文件超过大小限制（最大 ${formatFileSize(props.maxSize)}）`)
    input.value = ''
    fileForm.file = null
    return
  }
  if (props.allowedExtensions.length) {
    const dot = file.name.lastIndexOf('.')
    const extension = dot >= 0 ? file.name.slice(dot).toLowerCase() : ''
    if (!props.allowedExtensions.includes(extension)) {
      message.warning(`不支持的文件类型：${extension || '无扩展名'}`)
      input.value = ''
      fileForm.file = null
      return
    }
  }
  fileForm.file = file
}

function resetFileForm(): void {
  fileForm.file = null
  fileForm.title = ''
  fileForm.doc_type = ''
  fileForm.note = ''
  fileInputKey.value += 1
}

function resetLinkForm(): void {
  linkForm.title = ''
  linkForm.url = ''
  linkForm.doc_type = ''
  linkForm.note = ''
}

async function submitFile(): Promise<void> {
  actionError.value = null
  if (!fileForm.file) {
    message.warning('请选择要上传的文件')
    return
  }
  submitting.value = true
  try {
    const form = new FormData()
    form.append('file', fileForm.file, fileForm.file.name)
    if (fileForm.title.trim()) form.append('title', fileForm.title.trim())
    if (fileForm.doc_type.trim()) form.append('doc_type', fileForm.doc_type.trim())
    if (fileForm.note.trim()) form.append('note', fileForm.note.trim())
    await attachmentsApi.upload(props.partId, form)
    message.success('文件已上传')
    resetFileForm()
    await load()
  } catch (err) {
    actionError.value = err
  } finally {
    submitting.value = false
  }
}

async function submitLink(): Promise<void> {
  actionError.value = null
  if (!linkForm.title.trim()) {
    message.warning('请填写外链标题')
    return
  }
  if (!/^https?:\/\//i.test(linkForm.url.trim())) {
    message.warning('外链地址须以 http:// 或 https:// 开头')
    return
  }
  submitting.value = true
  try {
    const form = new FormData()
    form.append('title', linkForm.title.trim())
    form.append('url', linkForm.url.trim())
    if (linkForm.doc_type.trim()) form.append('doc_type', linkForm.doc_type.trim())
    if (linkForm.note.trim()) form.append('note', linkForm.note.trim())
    await attachmentsApi.upload(props.partId, form)
    message.success('外链已添加')
    resetLinkForm()
    await load()
  } catch (err) {
    actionError.value = err
  } finally {
    submitting.value = false
  }
}

function downloadUrl(attachmentId: string): string {
  return attachmentsApi.downloadUrl(attachmentId)
}

function removeAttachment(attachment: AttachmentView): void {
  dialog.warning({
    title: '删除附件',
    content: `确定删除“${attachment.title}”吗？删除后无法恢复（不会影响外部系统资料）。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      actionError.value = null
      try {
        await attachmentsApi.remove(props.partId, attachment.id)
        message.success('附件已删除')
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
      <span>附件</span>
      <span class="ps-muted">{{ attachments.length }} 项</span>
    </div>

    <ErrorAlert :error="listError" title="附件列表加载失败" />
    <div v-if="actionError" style="margin-bottom: 10px">
      <ErrorAlert :error="actionError" title="附件操作失败" />
    </div>

    <div v-if="canEdit" class="ps-upload-box">
      <div class="ps-row" style="margin-bottom: 10px">
        <NButton
          size="small"
          :type="mode === 'file' ? 'primary' : 'default'"
          @click="mode = 'file'"
        >
          上传文件
        </NButton>
        <NButton
          size="small"
          :type="mode === 'link' ? 'primary' : 'default'"
          @click="mode = 'link'"
        >
          添加外链
        </NButton>
        <span v-if="maxSize" class="ps-muted">单个文件最大 {{ formatFileSize(maxSize) }}</span>
      </div>

      <template v-if="mode === 'file'">
        <div class="ps-form-grid">
          <div class="ps-field">
            <label class="ps-field-label" for="attachment-file">文件</label>
            <input
              id="attachment-file"
              :key="fileInputKey"
              type="file"
              class="ps-file-input"
              :accept="acceptAttr()"
              @change="onFileChange"
            />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">标题（可选，默认使用文件名）</label>
            <NInput v-model:value="fileForm.title" placeholder="例如 Datasheet" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">资料类型（可选）</label>
            <NInput v-model:value="fileForm.doc_type" placeholder="例如 datasheet、原理图" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">备注（可选）</label>
            <NInput v-model:value="fileForm.note" />
          </div>
        </div>
        <div class="ps-actions" style="margin-top: 10px">
          <NButton type="primary" :loading="submitting" @click="submitFile">上传</NButton>
          <span v-if="fileForm.file" class="ps-muted">{{ fileForm.file.name }}</span>
        </div>
        <div class="ps-muted" style="margin-top: 6px">
          允许的扩展名：{{ allowedExtensions.length ? allowedExtensions.join(' ') : '由服务端配置' }}
        </div>
      </template>

      <template v-else>
        <div class="ps-form-grid">
          <div class="ps-field">
            <label class="ps-field-label">标题（必填）</label>
            <NInput v-model:value="linkForm.title" placeholder="例如 Datasheet" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">URL（必填，http/https）</label>
            <NInput v-model:value="linkForm.url" placeholder="https://..." />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">资料类型（可选）</label>
            <NInput v-model:value="linkForm.doc_type" placeholder="例如 datasheet" />
          </div>
          <div class="ps-field">
            <label class="ps-field-label">备注（可选）</label>
            <NInput v-model:value="linkForm.note" />
          </div>
        </div>
        <div class="ps-actions" style="margin-top: 10px">
          <NButton type="primary" :loading="submitting" @click="submitLink">添加外链</NButton>
        </div>
        <div class="ps-muted" style="margin-top: 6px">
          外链仅保存地址，服务器不会主动抓取内容。
        </div>
      </template>
    </div>

    <div class="ps-table-wrap" style="margin-top: 12px">
      <table class="ps-table">
        <thead>
          <tr>
            <th>类型</th>
            <th>标题 / 文件 / 链接</th>
            <th>资料类型</th>
            <th>备注</th>
            <th>上传者</th>
            <th>时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="attachment in attachments" :key="attachment.id">
            <td>
              <NTag size="small" :bordered="false">
                {{ attachment.kind === 'file' ? '文件' : '外链' }}
              </NTag>
            </td>
            <td class="ps-wrap">
              <div>{{ attachment.title }}</div>
              <div v-if="attachment.filename" class="ps-muted ps-mono">
                {{ attachment.filename }} · {{ formatFileSize(attachment.size_bytes) }}
              </div>
              <a
                v-if="attachment.url"
                :href="attachment.url"
                target="_blank"
                rel="noopener noreferrer"
                class="ps-muted ps-mono"
              >
                {{ attachment.url }}
              </a>
            </td>
            <td>{{ attachment.doc_type ?? '—' }}</td>
            <td class="ps-wrap">{{ attachment.note ?? '—' }}</td>
            <td>{{ attachment.created_by_username ?? '—' }}</td>
            <td class="ps-nowrap">{{ formatDateTime(attachment.created_at) }}</td>
            <td class="ps-nowrap">
              <div class="ps-actions">
                <button
                  v-if="canPreview(attachment)"
                  type="button"
                  class="ps-link"
                  @click="openPreview(attachment)"
                >
                  预览
                </button>
                <a
                  v-if="attachment.kind === 'file'"
                  class="ps-link"
                  :href="downloadUrl(attachment.id)"
                >
                  下载
                </a>
                <a
                  v-else-if="attachment.url"
                  class="ps-link"
                  :href="attachment.url"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  打开
                </a>
                <button
                  v-if="canEdit"
                  type="button"
                  class="ps-link"
                  @click="removeAttachment(attachment)"
                >
                  删除
                </button>
              </div>
            </td>
          </tr>
          <tr v-if="!attachments.length">
            <td colspan="7">
              <div class="ps-empty">{{ loading ? '加载中…' : '暂无附件' }}</div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <NModal
      v-model:show="previewOpen"
      preset="card"
      :title="previewAttachment ? `附件预览 · ${previewAttachment.title}` : '附件预览'"
      :style="{ width: 'min(1080px, calc(100vw - 24px))' }"
      :content-style="{ padding: '12px' }"
    >
      <template v-if="previewAttachment">
        <div class="ps-row" style="margin-bottom: 10px">
          <span class="ps-muted ps-mono">{{ previewAttachment.filename }}</span>
          <span class="ps-muted">
            {{ previewAttachment.mime }} · {{ formatFileSize(previewAttachment.size_bytes) }}
          </span>
          <a
            class="ps-link"
            style="margin-left: auto"
            :href="downloadUrl(previewAttachment.id)"
          >
            下载原文件
          </a>
        </div>
        <div
          v-if="previewIsImage"
          style="
            display: flex;
            align-items: center;
            justify-content: center;
            background: var(--ps-surface-muted);
            border: 1px solid var(--ps-border);
            border-radius: 8px;
            padding: 8px;
            max-height: 74vh;
            overflow: auto;
          "
        >
          <img
            :src="previewUrl(previewAttachment.id)"
            :alt="previewAttachment.title"
            style="max-width: 100%; max-height: 70vh; height: auto; display: block"
          />
        </div>
        <iframe
          v-else
          :src="previewUrl(previewAttachment.id)"
          :title="`PDF 预览 · ${previewAttachment.title}`"
          style="
            width: 100%;
            height: 74vh;
            border: 1px solid var(--ps-border);
            border-radius: 8px;
            background: var(--ps-surface-muted);
          "
        />
        <div class="ps-muted" style="margin-top: 8px">
          仅可预览服务端识别为图片或 PDF 的文件；外部链接不会在站内预览。若浏览器不支持内嵌 PDF，请下载后查看。
        </div>
      </template>
    </NModal>
  </div>
</template>
